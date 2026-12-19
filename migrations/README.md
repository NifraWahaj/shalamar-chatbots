# Database migrations

The database's tables are created and changed only here, by [Alembic](https://alembic.sqlalchemy.org/)
migrations in `versions/`, applied in order. The database records the last one applied (table
`alembic_version`), so none runs twice. Nothing else creates or alters a table.

**When they run.** Whenever the store opens a database (`src/shalamar/migrate.py`): the staff pages and the
WhatsApp bot each bring it up to date as they start, before anything reads it.
- A new database is created complete, by `0001_initial`.
- A database that already holds data is copied first, to `backups/before-migration-<from>-to-<to>-<time>.db`
  beside it.
- If both services start at once, a lock beside the database lets one migrate while the other waits.
- Each migration runs in its own transaction: one that fails leaves the database as it was before it.
- A database at a migration this code does not have (made by newer code) is refused.

**Changing the tables.**

1. `make migration m="add the child weight column"` writes `versions/0002_add_the_child_weight_column.py`.
   Number it in sequence (rename the revision to `0002` in the file and its name if Alembic gave it a
   random one), and say in its docstring what changes and why.
2. Fill in `upgrade()` with SQL, the way the store talks to the database:

   ```python
   def upgrade() -> None:
       op.get_bind().exec_driver_sql("ALTER TABLE child ADD COLUMN weight_kg REAL")
   ```

   Give a new column a default (or allow empty), so rows already there stay valid. For anything
   SQLite's `ALTER TABLE` cannot do (changing a column's type), create the new table, copy the rows,
   drop the old one and rename, all in the one migration.
3. `downgrade()`: the reverse, where it is safe; otherwise say to restore the backup taken before
   upgrading.
4. Use the new column in the store (`src/shalamar/store/`, the module for its area), and add a check to `tests/features/test_migrations.py` if
   the migration moves or changes data. `make check`.

A migration is never edited once it has been merged: it may already have run on the live database.
Write another one instead.

    make db-status    which migration the database is at, and the newest there is
    make migrate      bring the database up to date now (the services also do it on start)
    uv run alembic history
