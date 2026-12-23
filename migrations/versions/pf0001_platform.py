"""The platform's tables, as they were at the end of the first chain (0001 to 0008), which ended at
platform step 6 when the database started afresh (Nifra, 23 Dec 2026), in the platform's own words:
what an entry or alert is about is its `subject`, messages and case assignments are kept under
their `case_ref`, and no programme is a default. Each chatbot's tables are
its own chain's (the paediatric chatbot's: bots/paediatrics/src/shalamar_paediatrics/store/migrations/).

Revision: pf0001
Follows:  (the first)
Created:  2026-12-23"""

from alembic import op

revision = "pf0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    """
    CREATE TABLE household (
      id TEXT PRIMARY KEY,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE (channel, sender_id)
    )
    """,
    """
    CREATE TABLE audit (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      at TEXT NOT NULL,
      channel TEXT NOT NULL DEFAULT '',
      sender_id TEXT NOT NULL DEFAULT '',
      action TEXT NOT NULL,
      subject TEXT NOT NULL DEFAULT '',
      detail TEXT NOT NULL DEFAULT '',
      actor TEXT NOT NULL DEFAULT '',
      prev_hash TEXT NOT NULL DEFAULT '',
      hash TEXT NOT NULL DEFAULT '',
      family TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE message (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      case_ref TEXT,
      direction TEXT NOT NULL,
      kind TEXT NOT NULL DEFAULT '',
      text TEXT NOT NULL DEFAULT '',
      data TEXT NOT NULL DEFAULT '{}',
      at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX message_case ON message(case_ref)
    """,
    """
    CREATE TABLE hold (
      household_id TEXT PRIMARY KEY,
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT '',
      after_id INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE outbox (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      text TEXT NOT NULL,
      created_at TEXT NOT NULL,
      sent_at TEXT
    )
    """,
    """
    CREATE TABLE staff (
      id TEXT PRIMARY KEY,
      username TEXT NOT NULL UNIQUE,
      name TEXT NOT NULL,
      role TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      active INTEGER NOT NULL DEFAULT 1,
      failures INTEGER NOT NULL DEFAULT 0,
      locked_until TEXT,
      created_at TEXT NOT NULL,
      created_by TEXT NOT NULL DEFAULT '',
      last_login TEXT,
      job_title TEXT NOT NULL DEFAULT '',
      programmes TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE session (
      token_hash TEXT PRIMARY KEY,
      staff_id TEXT NOT NULL REFERENCES staff(id),
      created_at TEXT NOT NULL,
      expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE enrolment (
      phone TEXT PRIMARY KEY,
      mr_number TEXT NOT NULL,
      otp_hash TEXT,
      otp_expires_at TEXT,
      enabled INTEGER NOT NULL DEFAULT 1,
      enrolled_by TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      verified_at TEXT,
      programmes TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE seen_message (
      id TEXT PRIMARY KEY,
      at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE household_phone (
      phone TEXT PRIMARY KEY,
      household_id TEXT NOT NULL,
      relation TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE alert (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      at TEXT NOT NULL,
      kind TEXT NOT NULL,
      level TEXT NOT NULL DEFAULT 'warn',
      title TEXT NOT NULL,
      detail TEXT NOT NULL DEFAULT '',
      subject TEXT,
      sender_id TEXT NOT NULL DEFAULT '',
      key TEXT UNIQUE,
      seen_at TEXT,
      seen_by TEXT NOT NULL DEFAULT '',
      for_role TEXT NOT NULL DEFAULT '',
      for_staff TEXT NOT NULL DEFAULT '',
      programme TEXT NOT NULL,
      case_ref TEXT
    )
    """,
    """
    CREATE TABLE doctor_chat (
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      by TEXT NOT NULL,
      until TEXT NOT NULL,
      PRIMARY KEY (channel, sender_id)
    )
    """,
    """
    CREATE TABLE pause_all (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      reason TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE unavailable_notice (
      kind TEXT NOT NULL,
      since TEXT NOT NULL,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      at TEXT NOT NULL,
      PRIMARY KEY (kind, since, channel, sender_id)
    )
    """,
    """
    CREATE TABLE case_assignment (
      case_ref TEXT PRIMARY KEY,
      assignee_id TEXT NOT NULL,
      assignee_name TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT 'assigned',
      assigned_by TEXT NOT NULL DEFAULT '',
      assigned_at TEXT NOT NULL,
      escalated_from TEXT NOT NULL DEFAULT '',
      reviewed_by TEXT NOT NULL DEFAULT '',
      reviewed_at TEXT,
      note TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE access_policy (
      version INTEGER PRIMARY KEY AUTOINCREMENT,
      policy TEXT NOT NULL,
      changed_by TEXT NOT NULL DEFAULT '',
      changed_at TEXT NOT NULL,
      note TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE family_signin (
      phone TEXT PRIMARY KEY,
      failures INTEGER NOT NULL DEFAULT 0,
      locked_until TEXT
    )
    """,
    """
    CREATE TABLE announcement (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      kind TEXT NOT NULL,
      text TEXT NOT NULL,
      audience TEXT NOT NULL,
      audience_label TEXT NOT NULL DEFAULT '',
      sent_by TEXT NOT NULL,
      sent_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE announcement_delivery (
      announcement_id INTEGER NOT NULL,
      phone TEXT NOT NULL,
      channel TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL,
      PRIMARY KEY (announcement_id, phone)
    )
    """,
    """
    CREATE TABLE family_language (
      phone TEXT PRIMARY KEY,
      language TEXT NOT NULL,
      chosen_at TEXT NOT NULL,
      read_aloud INTEGER
    )
    """,
    """
    CREATE TABLE api_key (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      key_hash TEXT NOT NULL UNIQUE,
      created_by TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      revoked_at TEXT,
      last_used_at TEXT
    )
    """,
    """
    CREATE INDEX api_key_hash ON api_key (key_hash)
    """,
    """
    CREATE TABLE route (
      phone TEXT PRIMARY KEY,
      bot TEXT,
      menu_open INTEGER NOT NULL DEFAULT 0,
      finished INTEGER NOT NULL DEFAULT 0,
      last_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE case_number (
      programme TEXT NOT NULL,
      ref TEXT NOT NULL,
      number INTEGER NOT NULL,
      PRIMARY KEY (programme, ref),
      UNIQUE (programme, number)
    )
    """,
    """
    CREATE TABLE access_code (
      programme TEXT NOT NULL,
      subject TEXT NOT NULL,
      phone TEXT NOT NULL DEFAULT '',
      otp_hash TEXT,
      otp_expires_at TEXT,
      verified_at TEXT,
      issued_by TEXT NOT NULL DEFAULT '',
      issued_at TEXT NOT NULL,
      PRIMARY KEY (programme, subject)
    )
    """,
    """
    CREATE INDEX ix_access_code_phone ON access_code(phone)
    """,
    """
    CREATE TABLE consent (
      phone TEXT NOT NULL,
      programme TEXT NOT NULL,
      answer TEXT NOT NULL,
      at TEXT NOT NULL,
      PRIMARY KEY (phone, programme)
    )
    """,
    """
    CREATE TABLE signup (
      phone TEXT PRIMARY KEY,
      asking TEXT NOT NULL,
      told INTEGER NOT NULL DEFAULT 0,
      at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE family_history (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      household_id TEXT NOT NULL,
      subject TEXT NOT NULL DEFAULT '',
      action TEXT NOT NULL,
      words TEXT NOT NULL,
      at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX family_history_household ON family_history (household_id)
    """,
]
# Dropped in this order on the way down: each before what it points to.
DROPPED = [
    "family_history",
    "signup",
    "consent",
    "access_code",
    "case_number",
    "route",
    "api_key",
    "family_language",
    "announcement_delivery",
    "announcement",
    "family_signin",
    "access_policy",
    "case_assignment",
    "unavailable_notice",
    "pause_all",
    "doctor_chat",
    "alert",
    "household_phone",
    "seen_message",
    "enrolment",
    "session",
    "staff",
    "outbox",
    "hold",
    "message",
    "audit",
    "household",
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in TABLES:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    db = op.get_bind()
    for table in DROPPED:
        db.exec_driver_sql(f"DROP TABLE {table}")
