"""The paediatric chatbot's tables (children, assessments and their answers and findings, where each
family's conversation is, check-ins, medicine, clinician triage, the children's further MR numbers and
links, and the families' web app), as they were when the platform's first chain ended (platform step
6). In the platform's database file, after the platform's own tables: a child belongs to a household.

Revision: pd0001
Follows:  (the first)
Created:  2026-12-23"""

from alembic import op

revision = "pd0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    """
    CREATE TABLE child (
      id TEXT PRIMARY KEY,
      household_id TEXT NOT NULL REFERENCES household(id),
      label TEXT NOT NULL,
      dob TEXT,
      age_months_recorded REAL,
      age_recorded_at TEXT,
      emr_id TEXT,
      created_at TEXT NOT NULL,
      source TEXT NOT NULL DEFAULT 'parent'
    )
    """,
    """
    CREATE INDEX idx_child_household ON child(household_id)
    """,
    """
    CREATE TABLE assessment (
      id TEXT PRIMARY KEY,
      child_id TEXT NOT NULL REFERENCES child(id),
      started_at TEXT NOT NULL,
      completed_at TEXT,
      colour TEXT,
      action TEXT,
      escalated INTEGER NOT NULL DEFAULT 0,
      state TEXT NOT NULL DEFAULT 'active',
      parent_words TEXT NOT NULL DEFAULT '',
      rules_version TEXT
    )
    """,
    """
    CREATE INDEX idx_assessment_child ON assessment(child_id, started_at)
    """,
    """
    CREATE TABLE fact (
      assessment_id TEXT NOT NULL REFERENCES assessment(id),
      name TEXT NOT NULL,
      value TEXT NOT NULL,
      source TEXT NOT NULL,
      evidence TEXT NOT NULL DEFAULT '',
      recorded_at TEXT NOT NULL,
      PRIMARY KEY (assessment_id, name)
    )
    """,
    """
    CREATE TABLE finding (
      assessment_id TEXT NOT NULL REFERENCES assessment(id),
      name TEXT NOT NULL,
      colour TEXT NOT NULL,
      certain INTEGER NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      confidence REAL NOT NULL DEFAULT 1.0,
      weak_signs TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE conversation (
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      child_id TEXT,
      assessment_id TEXT,
      stage TEXT NOT NULL,
      pending TEXT,
      retried TEXT NOT NULL DEFAULT '[]',
      intros TEXT NOT NULL DEFAULT '[]',
      opening_text TEXT NOT NULL DEFAULT '',
      pending_age REAL,
      speaker TEXT,
      paused_stage TEXT,
      pending_change TEXT,
      updated_at TEXT NOT NULL,
      PRIMARY KEY (channel, sender_id)
    )
    """,
    """
    CREATE TABLE checkin (
      id TEXT PRIMARY KEY,
      assessment_id TEXT NOT NULL,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      child_id TEXT NOT NULL,
      due_at TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'scheduled',
      questions TEXT NOT NULL,
      answers TEXT NOT NULL DEFAULT '{}',
      outcome TEXT,
      note TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      sent_at TEXT,
      answered_at TEXT
    )
    """,
    """
    CREATE INDEX idx_checkin_due ON checkin(status, due_at)
    """,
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
    """
    CREATE INDEX idx_medicine_course_case ON medicine_course(assessment_id)
    """,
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
    """
    CREATE INDEX idx_medicine_prompt_due ON medicine_prompt(status, due_at)
    """,
    """
    CREATE INDEX idx_medicine_prompt_course ON medicine_prompt(course_id)
    """,
    """
    CREATE TABLE doctor_review (
      assessment_id TEXT PRIMARY KEY REFERENCES assessment(id),
      colour TEXT,
      findings TEXT NOT NULL DEFAULT '',
      by_name TEXT NOT NULL,
      at TEXT NOT NULL,
      outcome TEXT
    )
    """,
    """
    CREATE TABLE child_mr (
      child_id TEXT NOT NULL,
      mr TEXT NOT NULL,
      added_by TEXT NOT NULL DEFAULT '',
      added_at TEXT NOT NULL,
      PRIMARY KEY (child_id, mr)
    )
    """,
    """
    CREATE INDEX idx_child_mr_mr ON child_mr(mr)
    """,
    """
    CREATE TABLE child_link (
      child_id TEXT PRIMARY KEY,
      same_as TEXT NOT NULL,
      linked_by TEXT NOT NULL DEFAULT '',
      linked_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE family_session (
      token_hash TEXT PRIMARY KEY,
      phone TEXT NOT NULL,
      created_at TEXT NOT NULL,
      expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX family_session_phone ON family_session (phone)
    """,
    """
    CREATE TABLE push_subscription (
      endpoint TEXT PRIMARY KEY,
      phone TEXT NOT NULL,
      p256dh TEXT NOT NULL,
      auth TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX push_subscription_phone ON push_subscription (phone)
    """,
]
# Dropped in this order on the way down: each before what it points to.
DROPPED = [
    "push_subscription",
    "family_session",
    "child_link",
    "child_mr",
    "doctor_review",
    "medicine_prompt",
    "medicine_course",
    "checkin",
    "conversation",
    "finding",
    "fact",
    "assessment",
    "child",
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in TABLES:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    db = op.get_bind()
    for table in DROPPED:
        db.exec_driver_sql(f"DROP TABLE {table}")
