"""
Bringing the database's tables up to date: the migrations in migrations/versions/ (Alembic),
applied in order, each recorded in the database (table alembic_version) so none runs twice.

The store calls `upgrade` whenever it opens a database, so a new database is created complete
and an older one is brought forward, with its data, before anything reads it. Two things make
that safe on the live machine, where the staff pages and the WhatsApp bot open the same file:

  - a lock beside the database file: if both start at once, one migrates and the other waits,
    then finds nothing left to do;
  - a copy of the database is taken first (backups/before-migration-...db), whenever a
    database that already holds data is about to change.

A database from a newer version of the code than this one (a revision this code does not have)
is refused: running old code on it could misread or damage what the newer code wrote.

    uv run alembic current | history | upgrade head      (alembic.ini; the same database)
    uv run alembic revision -m "what changes"            a new migration, to fill in
"""

from __future__ import annotations

import contextlib
import fcntl
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from shalamar import settings
from shalamar.paths import ROOT

ALEMBIC_INI = ROOT / "alembic.ini"


class MigrationError(Exception):
    """The database cannot be brought up to date by this code: the message says why."""


def default_path() -> Path:
    return settings.get().triage_db


def _config(path: Path):
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["url"] = f"sqlite:///{path}"
    return cfg


@cache
def _script():
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_config(default_path()))


def head() -> str:
    """The newest migration this code has."""
    heads = _script().get_heads()
    if len(heads) != 1:
        raise MigrationError(f"migrations/versions/ has {len(heads)} latest migrations; it must have one.")
    return heads[0]


def _known(revision: str) -> bool:
    from alembic.util import CommandError

    try:
        return _script().get_revision(revision) is not None
    except CommandError:
        return False


def current(path: Path) -> str | None:
    """The migration the database is at; None for a new database."""
    if not path.exists():
        return None
    with contextlib.closing(sqlite3.connect(path)) as db:
        has = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'").fetchone()
        row = db.execute("SELECT version_num FROM alembic_version").fetchone() if has else None
    return row[0] if row else None


def _holds_data(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    with contextlib.closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    lock = path.with_name(path.name + ".migrate.lock")
    with lock.open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _backup(path: Path, at: str | None) -> Path:
    folder = path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = folder / f"before-migration-{at or 'none'}-to-{head()}-{stamp}.db"
    with contextlib.closing(sqlite3.connect(path)) as src, contextlib.closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


def upgrade(path: Path | None = None) -> str | None:
    """Bring the database at `path` to the newest migration. Returns the backup taken, if any."""
    from alembic import command

    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    want = head()
    if current(path) == want:
        return None  # the usual case: nothing to do, and no lock needed
    with _locked(path):
        at = current(path)  # again: another process may have just done it
        if at == want:
            return None
        if at is not None and not _known(at):
            raise MigrationError(
                f"{path} is at migration {at}, which this code does not have: it was made by a newer "
                "version. Run that version, or restore a backup made by this one."
            )
        backup = _backup(path, at) if _holds_data(path) else None
        command.upgrade(_config(path), "head")
        return str(backup) if backup else None
