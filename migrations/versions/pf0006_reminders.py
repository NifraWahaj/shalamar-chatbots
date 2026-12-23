"""Medicine reminders of every chatbot (src/shalamar/medicine.py): the courses doctors add to a case,
and each message sent or waiting to be sent for them.

Revision: pf0006
Follows:  pf0005
Created:  2026-12-24"""

from alembic import op

revision = "pf0006"
down_revision = "pf0005"
branch_labels = None
depends_on = None

TABLES = [
    """
    CREATE TABLE reminder_course (
      id TEXT PRIMARY KEY,
      programme TEXT NOT NULL,
      case_ref TEXT NOT NULL,
      case_number TEXT NOT NULL,
      subject TEXT NOT NULL DEFAULT '',
      name TEXT NOT NULL DEFAULT '',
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
    "CREATE INDEX idx_reminder_course_case ON reminder_course(programme, case_ref)",
    "CREATE INDEX idx_reminder_course_sender ON reminder_course(sender_id)",
    """
    CREATE TABLE reminder_message (
      id TEXT PRIMARY KEY,
      course_id TEXT NOT NULL REFERENCES reminder_course(id),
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
    "CREATE INDEX idx_reminder_message_due ON reminder_message(status, due_at)",
    "CREATE INDEX idx_reminder_message_course ON reminder_message(course_id)",
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in TABLES:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    db = op.get_bind()
    for table in ("reminder_message", "reminder_course"):
        db.exec_driver_sql(f"DROP TABLE {table}")
