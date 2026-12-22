"""One staff portal for both chatbots: the programme each staff account works in, diabetes
patients registered at the desk, a case number for every case, and alerts by programme.

Revision: 0003
Follows:  0002

    staff.programmes   the programmes a staff member sees ("paediatrics", "diabetes"),
                       comma-separated; accounts made before this see paediatrics.
                       Administrators see every programme whatever this says.
    alert.programme    which programme an alert belongs to; earlier alerts are paediatric
    patient            a diabetes patient registered at the desk: their number, name and MR
                       number, and their one-time code (stored only as a hash, like a child's)
    case_number        P-0001, D-0001: one sequence per programme, given in the order the
                       cases started and never reused
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _columns(db, table: str) -> set[str]:
    return {r[1] for r in db.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}


def upgrade() -> None:
    db = op.get_bind()
    if "programmes" not in _columns(db, "staff"):
        db.exec_driver_sql("ALTER TABLE staff ADD COLUMN programmes TEXT NOT NULL DEFAULT 'paediatrics'")
    if "programme" not in _columns(db, "alert"):
        db.exec_driver_sql("ALTER TABLE alert ADD COLUMN programme TEXT NOT NULL DEFAULT 'paediatrics'")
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
    db.exec_driver_sql(
        """CREATE TABLE IF NOT EXISTS case_number (
  programme TEXT NOT NULL,
  ref TEXT NOT NULL,
  number INTEGER NOT NULL,
  PRIMARY KEY (programme, ref),
  UNIQUE (programme, number)
)"""
    )


def downgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("DROP TABLE IF EXISTS case_number")
    db.exec_driver_sql("DROP TABLE IF EXISTS patient")
    db.exec_driver_sql("ALTER TABLE alert DROP COLUMN programme")
    db.exec_driver_sql("ALTER TABLE staff DROP COLUMN programmes")
