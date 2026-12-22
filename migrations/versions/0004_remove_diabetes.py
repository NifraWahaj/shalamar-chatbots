"""The diabetes chatbot is no longer plugged in (Nifra, 22 Dec 2026): its desk registrations and
programme data go. Its authors plug it in again through the shared interface, with their own
tables.

Revision: 0004
Follows:  0003

    patient            dropped: it held only diabetes patients registered at the desk
    staff.programmes   "diabetes" taken out; an account left with none sees paediatrics
    enrolment.programmes  "diabetes" taken out; a number left with none has no programme
    case_number        diabetes case numbers deleted
    alert              diabetes alerts deleted

A downgrade puts the patient table back, empty: the rows cannot come back.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

_GONE = "diabetes"


# The two comma-separated list columns: (the rows that name it, the update), written out in full.
_LISTS = {
    "staff": (
        "SELECT rowid, programmes FROM staff WHERE programmes LIKE '%diabetes%'",
        "UPDATE staff SET programmes=? WHERE rowid=?",
        "paediatrics",
    ),
    "enrolment": (
        "SELECT rowid, programmes FROM enrolment WHERE programmes LIKE '%diabetes%'",
        "UPDATE enrolment SET programmes=? WHERE rowid=?",
        "",
    ),
}


def _without(db, table: str) -> None:
    """Take "diabetes" out of a comma-separated list of programmes."""
    select, update, empty = _LISTS[table]
    for rowid, listed in db.exec_driver_sql(select).fetchall():
        kept = ",".join(p.strip() for p in (listed or "").split(",") if p.strip() and p.strip() != _GONE)
        db.exec_driver_sql(update, (kept or empty, rowid))


def upgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("DROP INDEX IF EXISTS ux_patient_mr")
    db.exec_driver_sql("DROP INDEX IF EXISTS ix_patient_phone")
    db.exec_driver_sql("DROP TABLE IF EXISTS patient")
    _without(db, "staff")
    _without(db, "enrolment")
    db.exec_driver_sql("DELETE FROM case_number WHERE programme=?", (_GONE,))
    db.exec_driver_sql("DELETE FROM alert WHERE programme=?", (_GONE,))


def downgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql(
        """CREATE TABLE IF NOT EXISTS patient (
  id TEXT PRIMARY KEY,
  phone TEXT NOT NULL,
  programme TEXT NOT NULL,
  name TEXT NOT NULL,
  mr TEXT NOT NULL,
  otp_hash TEXT,
  otp_expires_at TEXT,
  verified_at TEXT,
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT ''
)"""
    )
    db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_patient_phone ON patient(phone)")
    db.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ux_patient_mr ON patient(programme, lower(mr))")
