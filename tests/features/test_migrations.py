"""The database's tables: created and changed only by the migrations (migrations/, src/shalamar/migrate.py).

    uv run pytest tests/features/test_migrations.py

A new database is created complete; one from newer code is refused; a migration that fails changes
nothing; two services opening the database at once migrate it once.
"""

import contextlib
import shutil
import sqlite3
import threading

import pytest

from shalamar import migrate
from shalamar.store import SQLiteStore


def _cols(path, table):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def _sql(path, *statements):
    with contextlib.closing(sqlite3.connect(path)) as db:
        for s in statements:
            db.execute(*s) if isinstance(s, tuple) else db.execute(s)
        db.commit()


def test_a_new_database(check, tmp_path):
    path = tmp_path / "new.db"
    check("is created at the newest migration", (migrate.upgrade(path), migrate.current(path)), (None, migrate.head()))
    check(
        "with every table", {"household", "child", "assessment", "audit", "staff", "pause_all"} <= _tables(path), True
    )
    check("and opening it again changes nothing", migrate.upgrade(path), None)
    check("no backup of an empty database", (tmp_path / "backups").exists(), False)


def _tables(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_a_database_from_newer_code_is_refused(check, tmp_path):
    path = tmp_path / "newer.db"
    migrate.upgrade(path)
    _sql(path, "UPDATE alembic_version SET version_num = '9999'")
    with pytest.raises(migrate.MigrationError, match="made by a newer version"):
        SQLiteStore(path)


def test_the_migrations_form_one_line(check):
    script = migrate._script()
    revisions = list(script.walk_revisions())
    check("one newest migration", len(script.get_heads()), 1)
    check("one first migration", [r.revision for r in revisions if r.down_revision is None], ["0001"])
    check(
        "each file is named after its migration",
        [r.revision for r in revisions if not r.path.rsplit("/", 1)[-1].startswith(r.revision + "_")],
        [],
    )
    check("each says what it does", [r.revision for r in revisions if not (r.doc or "").strip()], [])


@pytest.fixture
def broken_migrations(tmp_path, monkeypatch):
    """This project's migrations, and one more that adds a column, then fails."""
    root = tmp_path / "project"
    shutil.copytree(migrate.ROOT / "migrations", root / "migrations", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(migrate.ALEMBIC_INI, root / "alembic.ini")
    (root / "migrations" / "versions" / "9001_broken.py").write_text(
        f'"""Adds a column, then fails."""\n'
        "from alembic import op\n\n"
        f"revision = '9001'\ndown_revision = {migrate.head()!r}\nbranch_labels = None\ndepends_on = None\n\n"
        "def upgrade():\n"
        "    op.get_bind().exec_driver_sql('ALTER TABLE staff ADD COLUMN half_done TEXT')\n"
        "    raise RuntimeError('this migration fails')\n\n"
        "def downgrade():\n    pass\n"
    )
    before = migrate.head()
    monkeypatch.setattr(migrate, "ALEMBIC_INI", root / "alembic.ini")
    migrate._script.cache_clear()
    yield before  # the newest migration before the broken one
    migrate._script.cache_clear()


def test_a_migration_that_fails_changes_nothing(check, tmp_path, broken_migrations):
    path = tmp_path / "db.db"
    with pytest.raises(RuntimeError, match="this migration fails"):
        migrate.upgrade(path)
    check("the database stays at the migration before", migrate.current(path), broken_migrations)
    check("and the failed one's change is undone", "half_done" in _cols(path, "staff"), False)


def test_two_services_opening_it_at_once(check, tmp_path):
    path = tmp_path / "shared.db"
    errors = []

    def open_it():
        try:
            migrate.upgrade(path)
        except Exception as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("none fails", errors, [])
    check("the database is migrated, once", migrate.current(path), migrate.head())
