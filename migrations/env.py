"""
How Alembic reaches the database: the file the app uses, each migration in a transaction of
its own, so one that fails leaves the database as it was before it.

Run through src/shalamar/migrate.py (the app does, when it opens the database) or the `alembic` command
(alembic.ini). There are no SQLAlchemy models: migrations are written as SQL, the way the
store itself talks to the database.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, event

from shalamar import migrate

config = context.config


def _engine():
    url = config.attributes.get("url") or f"sqlite:///{migrate.default_path()}"
    engine = create_engine(url)

    # Python's sqlite3 commits before every CREATE or ALTER on its own; switch that off and
    # begin the transaction ourselves, so a migration's DDL rolls back with it on failure.
    @event.listens_for(engine, "connect")
    def _no_autocommit(dbapi_conn, _record):
        dbapi_conn.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def run_migrations_online() -> None:
    engine = _engine()
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=None,
                transaction_per_migration=True,
                transactional_ddl=True,  # SQLite rolls DDL back too, once the BEGIN is ours (above)
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) migrations are not supported: run them against the database.")
run_migrations_online()
