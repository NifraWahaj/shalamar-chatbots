"""The children's medicine reminders are kept by the platform now, with every chatbot's
(migrations/versions/pf0006_reminders.py): the two tables that held them go.

Revision: pd0002
Follows:  pd0001
Created:  2026-12-24"""

from alembic import op

revision = "pd0002"
down_revision = "pd0001"
branch_labels = None
depends_on = None

TABLES = [
    """
    CREATE TABLE medicine_course (
      id TEXT PRIMARY KEY,
      assessment_id TEXT NOT NULL,
      child_id TEXT NOT NULL,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      medicine TEXT NOT NULL,
      strength TEXT NOT NULL DEFAULT '',
      dose TEXT NOT NULL,
      per_day INTEGER NOT NULL,
      times TEXT NOT NULL,
      food TEXT NOT NULL DEFAULT '',
      days INTEGER NOT NULL,
      start_date TEXT NOT NULL,
      reminder TEXT NOT NULL,
      prescribed_by TEXT NOT NULL DEFAULT '',
      entered_by TEXT NOT NULL DEFAULT '',
      entered_by_id TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'active',
      stopped_by TEXT NOT NULL DEFAULT '',
      stopped_at TEXT,
      created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_medicine_course_case ON medicine_course(assessment_id)",
    """
    CREATE TABLE medicine_prompt (
      id TEXT PRIMARY KEY,
      course_id TEXT NOT NULL,
      kind TEXT NOT NULL,
      day INTEGER NOT NULL,
      dose_time TEXT NOT NULL DEFAULT '',
      due_at TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'scheduled',
      answer TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT '',
      sent_at TEXT,
      answered_at TEXT
    )
    """,
    "CREATE INDEX idx_medicine_prompt_due ON medicine_prompt(status, due_at)",
    "CREATE INDEX idx_medicine_prompt_course ON medicine_prompt(course_id)",
]


def upgrade() -> None:
    db = op.get_bind()
    for table in ("medicine_prompt", "medicine_course"):
        db.exec_driver_sql(f"DROP TABLE {table}")


def downgrade() -> None:
    db = op.get_bind()
    for statement in TABLES:
        db.exec_driver_sql(statement)
