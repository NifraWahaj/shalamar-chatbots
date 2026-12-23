"""
How Alembic reaches the database for the paediatric chatbot's migrations (src/shalamar/migrate.py,
`run_env`), recorded in its own table (alembic_version_paediatrics).
"""

from __future__ import annotations

from alembic import context

from shalamar import migrate

migrate.run_env(context)
