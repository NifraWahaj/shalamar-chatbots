# Database migrations

The database's tables are created and changed only by [Alembic](https://alembic.sqlalchemy.org/)
migrations, applied in order. Nothing else creates or alters a table.

**Separate chains in one file.** The migrations of the platform's tables are in `versions/` and are recorded
in the table `alembic_version`. Each chatbot has its own tables and its own chain of migrations, recorded
in its own table. The chain of the Paediatrics chatbot is in `bots/paediatrics/src/shalamar_paediatrics/store/migrations/`
(`alembic_version_paediatrics`). The platform's migrations run first, followed by those of each chatbot, in the same file
(`src/shalamar/migrate.py`, `Chain`).

**Initial migrations.** The platform's first chain (0001 to 0008) was replaced by one migration for
each chain, `pf0001` and `pd0001`, that create the tables as they were at that point
(`tests/features/schema_before_step6.json` holds the schema, and a test compares it). A database
from before then is refused. In that case, start with a new database.

**Execution.** Migrations run whenever a store opens a database. The staff portal and the WhatsApp service
each update the database when they start, before any data is read.
- A new database is created complete.
- A database that already holds rows is copied first, to
  `backups/before-migration-[<chain>-]<from>-to-<to>-<time>.db` beside it.
- If both services start at once, a lock beside the database lets one migrate while the other waits.
- Each migration runs in its own transaction. A migration that fails leaves the database unchanged.
- A database at a migration this code does not have (made by newer code) is refused.

**Changing the tables.**

1. `make migration m="add the staff phone column"` writes the platform's next migration,
   `versions/pf00NN_add_the_staff_phone_column.py`, with the next free number; `make migration chain=paediatrics m="..."` that
   of the Paediatrics chatbot (`pd00NN_...`). State in the docstring what changes and why.
2. Fill in `upgrade()` with SQL, as the store does:

   ```python
   def upgrade() -> None:
       op.get_bind().exec_driver_sql("ALTER TABLE staff ADD COLUMN phone TEXT")
   ```

   Give a new column a default (or allow empty), so that existing rows remain valid. For anything
   SQLite's `ALTER TABLE` cannot do (changing a column's type), create the new table, copy the rows,
   drop the old one and rename, all in the one migration. A chain changes only its own tables.
3. Write the reverse change in `downgrade()` where this is safe. Otherwise, state that the backup made
   before the upgrade must be restored.
4. Use the new column in its store (`src/shalamar/store/` or the chatbot's), and add a check to
   `tests/features/test_migrations.py` if the migration moves or changes data. Then run `make check`.

Never edit a migration that has been merged, because it may already have run on the live database. Write a
new migration instead.

    make db-status    where the database is in each chain, and the newest each has
    make migrate      bring the database up to date now (the services also do it on start)
