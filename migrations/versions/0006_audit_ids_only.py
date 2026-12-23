"""The Audit Log keeps IDs only (Nifra, 22 Dec 2026): no phone numbers, names, MR numbers,
parents' words, medicines or notes. What a family's entries said lives in the family's own history,
deleted with the family; the log refers to it.

Revision: 0006
Follows:  0005

    audit.family     the family an entry is about (household id), in place of the phone number
                     that sender_id held. Entries already written keep their sender_id: the log is
                     sealed (each entry's fingerprint covers it), so they are not changed.
    family_history   what a family's log entries said in words (a child's name before and after
                     a correction, an MR number added or removed, the number before a change, a
                     medicine, a doctor's note, the parent's own words): one row per entry, the
                     entry holding only its id. Deleted with the family.

A downgrade drops both; entries written since then lose the family they named, and their words.
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("ALTER TABLE audit ADD COLUMN family TEXT NOT NULL DEFAULT ''")
    db.exec_driver_sql(
        """CREATE TABLE family_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  household_id TEXT NOT NULL,
  child_id TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL,
  words TEXT NOT NULL,
  at TEXT NOT NULL
)"""
    )
    db.exec_driver_sql("CREATE INDEX family_history_household ON family_history (household_id)")


def downgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("DROP TABLE family_history")
    db.exec_driver_sql("ALTER TABLE audit DROP COLUMN family")
