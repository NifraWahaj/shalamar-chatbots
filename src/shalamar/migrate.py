"""
Bringing the database's tables up to date: each owner's migrations (Alembic), applied in order, each
recorded in the database so none runs twice. The platform's are in migrations/versions/ (table
alembic_version); each chatbot keeps its own tables with its own chain, recorded in its own table
(the paediatric chatbot's: bots/paediatrics/src/shalamar_paediatrics/store/migrations/, alembic_version_paediatrics),
run after the platform's, in the same file (`Chain`).

Each store calls `upgrade` with its chain whenever it opens a database, so a new database is created
complete and an older one is brought forward, with its data, before anything reads it. Two things
make that safe on the live machine, where the staff pages and the WhatsApp bot open the same file:

  - a lock beside the database file: if both start at once, one migrates and the other waits,
    then finds nothing left to do;
  - a copy of the database is taken first (backups/before-migration-...db), whenever a
    database that already holds data is about to change.

A database from a newer version of the code than this one (a revision this code does not have)
is refused: running old code on it could misread or damage what the newer code wrote. So is one from
before the chains started afresh (platform step 6): it cannot be brought forward.

    uv run alembic current | history | upgrade head      (alembic.ini; the same database)
    uv run alembic revision -m "what changes"            a new migration, to fill in
"""

from __future__ import annotations

import contextlib
import fcntl
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

from shalamar import settings
from shalamar.paths import ROOT

ALEMBIC_INI = ROOT / "alembic.ini"


@dataclass(frozen=True)
class Chain:
    """One owner's migrations: its folder (env.py and versions/), the table that records where a
    database is in it, and the revisions from before it started afresh, which cannot be brought
    forward."""

    name: str
    location: Path
    version_table: str
    retired: frozenset[str] = frozenset()


# The platform's tables. Its first chain (0001 to 0008) ended at platform step 6, when it started
# again from one migration that creates its tables as they were (Nifra: a fresh start, 23 Dec 2026).
PLATFORM = Chain(
    "platform",
    ROOT / "migrations",
    "alembic_version",
    retired=frozenset(f"{n:04d}" for n in range(1, 9)),
)


class MigrationError(Exception):
    """The database cannot be brought up to date by this code: the message says why."""


def default_path() -> Path:
    return settings.get().triage_db


def _config(path: Path, chain: Chain | None = None):
    chain = chain or PLATFORM
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(chain.location))
    cfg.attributes["url"] = f"sqlite:///{path}"
    cfg.attributes["version_table"] = chain.version_table
    return cfg


@cache
def _script(chain: Chain | None = None):
    chain = chain or PLATFORM
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_config(default_path(), chain))


def head(chain: Chain | None = None) -> str:
    """The newest migration this code has in the chain."""
    chain = chain or PLATFORM
    heads = _script(chain).get_heads()
    if len(heads) != 1:
        raise MigrationError(f"{chain.location}/versions has {len(heads)} latest migrations; it must have one.")
    return heads[0]


def _known(revision: str, chain: Chain | None = None) -> bool:
    chain = chain or PLATFORM
    from alembic.util import CommandError

    try:
        return _script(chain).get_revision(revision) is not None
    except CommandError:
        return False


def current(path: Path, chain: Chain | None = None) -> str | None:
    """The migration the database is at in the chain; None for a database it has not touched."""
    chain = chain or PLATFORM
    if not path.exists():
        return None
    with contextlib.closing(sqlite3.connect(path)) as db:
        has = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (chain.version_table,)).fetchone()
        row = db.execute(f"SELECT version_num FROM {chain.version_table}").fetchone() if has else None  # noqa: S608 - the chain's own table
    return row[0] if row else None


def _holds_data(path: Path) -> bool:
    """Whether any table holds a row (a database another chain has only just created does not)."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with contextlib.closing(sqlite3.connect(path)) as db:
        tables = [
            r[0]
            for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND name NOT LIKE 'alembic_version%'"
            )
        ]
        return any(db.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone() for t in tables)  # noqa: S608 - names from the file itself


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    lock = path.with_name(path.name + ".migrate.lock")
    with lock.open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _backup(path: Path, at: str | None, chain: Chain | None = None) -> Path:
    chain = chain or PLATFORM
    folder = path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    owner = "" if chain.name == PLATFORM.name else f"{chain.name}-"
    target = folder / f"before-migration-{owner}{at or 'none'}-to-{head(chain)}-{stamp}.db"
    with contextlib.closing(sqlite3.connect(path)) as src, contextlib.closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


def upgrade(path: Path | None = None, chain: Chain | None = None) -> str | None:
    """Bring the database at `path` to the chain's newest migration. Returns the backup taken, if
    any."""
    chain = chain or PLATFORM
    from alembic import command

    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    want = head(chain)
    if current(path, chain) == want:
        return None  # the usual case: nothing to do, and no lock needed
    with _locked(path):
        at = current(path, chain)  # again: another process may have just done it
        if at == want:
            return None
        if at in chain.retired:
            raise MigrationError(
                f"{path} is at migration {at}, from before the database was started afresh (platform "
                "step 6): it cannot be brought forward. Start from a new database."
            )
        if at is not None and not _known(at, chain):
            raise MigrationError(
                f"{path} is at migration {at}, which this code does not have: it was made by a newer "
                "version. Run that version, or restore a backup made by this one."
            )
        backup = _backup(path, at, chain) if _holds_data(path) else None
        command.upgrade(_config(path, chain), "head")
        return str(backup) if backup else None


def run_env(context: Any) -> None:
    """A chain's env.py: Alembic reaches the database the app uses, each migration in a transaction
    of its own (so one that fails leaves the database as it was before it), recorded in the chain's
    own table."""
    from sqlalchemy import create_engine, event

    config = context.config
    if context.is_offline_mode():
        raise SystemExit("Offline (SQL script) migrations are not supported: run them against the database.")
    url = config.attributes.get("url") or f"sqlite:///{default_path()}"
    engine = create_engine(url)

    # Python's sqlite3 commits before every CREATE or ALTER on its own; switch that off and
    # begin the transaction ourselves, so a migration's DDL rolls back with it on failure.
    @event.listens_for(engine, "connect")
    def _no_autocommit(dbapi_conn, _record):
        dbapi_conn.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=None,
                transaction_per_migration=True,
                transactional_ddl=True,  # SQLite rolls DDL back too, once the BEGIN is ours (above)
                version_table=config.attributes.get("version_table") or "alembic_version",
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


_CHAINS: dict[str, Chain] = {}


def register(chain: Chain) -> Chain:
    """A chatbot's own chain, made known by its store when it is imported (for `chains`)."""
    _CHAINS[chain.name] = chain
    return chain


def with_chatbots() -> list[Chain]:
    """Every chain, after importing each chatbot listed in CHATBOTS so their stores register their
    own (for the make targets, which run outside the services). A chatbot that cannot be imported
    is named and skipped: its chain is then missing from what they show."""
    import importlib

    from shalamar import plug

    for module in plug.listed(settings.get().chatbots):
        try:
            importlib.import_module(module)
        except Exception as exc:  # reported; the others are still shown
            print(f"{module}: not imported ({type(exc).__name__}: {exc}); its migrations are not shown")
    return chains()


def chains() -> list[Chain]:
    """The platform's chain, then each chatbot's whose store has been imported."""
    return [PLATFORM, *_CHAINS.values()]


def chain_named(name: str) -> Chain:
    found = next((c for c in chains() if c.name == name), None)
    if found is None:
        raise MigrationError(f"No chain of migrations is called {name!r}: {', '.join(c.name for c in chains())}.")
    return found


def new_revision(message: str, chain: Chain | None = None) -> str:
    """A new migration to fill in, next in the chain: its file, named for its number."""
    from alembic import command

    chain = chain or PLATFORM
    prefix = "pf" if chain.name == PLATFORM.name else chain.name[:2]
    number = max(int(r.revision[len(prefix) :]) for r in _script(chain).walk_revisions()) + 1
    script = command.revision(_config(default_path(), chain), message=message, rev_id=f"{prefix}{number:04d}")
    _script.cache_clear()
    return str(getattr(script, "path", script))
