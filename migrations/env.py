"""
How Alembic reaches the database for the platform's migrations (src/shalamar/migrate.py, `run_env`).

Run through src/shalamar/migrate.py (the app does, when it opens the database) or the `alembic` command
(alembic.ini). There are no SQLAlchemy models: migrations are written as SQL, the way the
store itself talks to the database.
"""

from __future__ import annotations

from alembic import context

from shalamar import migrate

migrate.run_env(context)
