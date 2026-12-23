# Database migrations

The database's tables are created and changed only by [Alembic](https://alembic.sqlalchemy.org/)
migrations, applied in order. Nothing else creates or alters a table.

**Two owners, one file.** The platform's tables are migrated here, in `versions/`, recorded in the
table `alembic_version`. Each chatbot keeps its own tables with its own chain of migrations, recorded
in its own table: the paediatric chatbot's are in `bots/paediatrics/src/shalamar_paediatrics/store/migrations/`
(`alembic_version_paediatrics`). The platform's run first, then each chatbot's, in the same file
(`src/shalamar/migrate.py`, `Chain`).

**A fresh start.** The platform's first chain (0001 to 0008) ended at platform step 6, when both
chains started again from one migration each, `pf0001` and `pd0001`, that create the tables exactly
as they were (`tests/features/schema_before_step6.json` holds them, and a test compares). A database
from before then is refused: start from a new one.

**When they run.** Whenever a store opens a database: the staff pages and the WhatsApp bot each bring
it up to date as they start, before anything reads it.
- A new database is created complete.
- A database that already holds rows is copied first, to
  `backups/before-migration-[<chain>-]<from>-to-<to>-<time>.db` beside it.
- If both services start at once, a lock beside the database lets one migrate while the other waits.
- Each migration runs in its own transaction: one that fails leaves the database as it was before it.
- A database at a migration this code does not have (made by newer code) is refused.

**Changing the tables.**

1. `make migration m="add the staff phone column"` writes the platform's next migration,
   `versions/pf0002_add_the_staff_phone_column.py`; `make migration chain=paediatrics m="..."` the
   paediatric chatbot's (`pd0002_...`). Say in its docstring what changes and why.
2. Fill in `upgrade()` with SQL, the way the store talks to the database:

   ```python
   def upgrade() -> None:
       op.get_bind().exec_driver_sql("ALTER TABLE staff ADD COLUMN phone TEXT")
   ```

   Give a new column a default (or allow empty), so rows already there stay valid. For anything
   SQLite's `ALTER TABLE` cannot do (changing a column's type), create the new table, copy the rows,
   drop the old one and rename, all in the one migration. A chain changes only its own tables.
3. `downgrade()`: the reverse, where it is safe; otherwise say to restore the backup taken before
   upgrading.
4. Use the new column in its store (`src/shalamar/store/` or the chatbot's), and add a check to
   `tests/features/test_migrations.py` if the migration moves or changes data. `make check`.

A migration is never edited once it has been merged: it may already have run on the live database.
Write another one instead.

    make db-status    where the database is in each chain, and the newest each has
    make migrate      bring the database up to date now (the services also do it on start)
