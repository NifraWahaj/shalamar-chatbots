"""Every chatbot's research study (src/shalamar/study.py): the doctor's triage and findings on a case,
and the code each patient has in the case data. A code outlives its patient: when a family is
removed, the number stays, with nobody's name to it, so that it is never given to another.

Revision: pf0007
Follows:  pf0006
Created:  2026-12-24"""

from alembic import op

revision = "pf0007"
down_revision = "pf0006"
branch_labels = None
depends_on = None

TABLES = [
    """
    CREATE TABLE doctor_finding (
      programme TEXT NOT NULL,
      case_ref TEXT NOT NULL,
      household_id TEXT NOT NULL,
      outcome TEXT,
      findings TEXT NOT NULL DEFAULT '',
      hospital TEXT,
      by_name TEXT NOT NULL,
      at TEXT NOT NULL,
      PRIMARY KEY (programme, case_ref)
    )
    """,
    """
    CREATE TABLE study_code (
      programme TEXT NOT NULL,
      number INTEGER NOT NULL,
      subject TEXT,
      household_id TEXT,
      PRIMARY KEY (programme, number),
      UNIQUE (programme, subject)
    )
    """,
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in TABLES:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    db = op.get_bind()
    for table in ("study_code", "doctor_finding"):
        db.exec_driver_sql(f"DROP TABLE {table}")
