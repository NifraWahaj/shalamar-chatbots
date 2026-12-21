"""The database: every table and index the chatbot, the staff portal and the families' web app use.

Revision: 0001
Follows:  (none)

Run once on a new, empty database. Later changes to the tables are later migrations.
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = [
    """CREATE TABLE household (
  id TEXT PRIMARY KEY,
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (channel, sender_id)
)""",
    """CREATE TABLE child (
  id TEXT PRIMARY KEY,
  household_id TEXT NOT NULL REFERENCES household(id),
  label TEXT NOT NULL,
  dob TEXT,
  age_months_recorded REAL,
  age_recorded_at TEXT,
  emr_id TEXT,
  created_at TEXT NOT NULL
, source TEXT NOT NULL DEFAULT 'parent')""",
    """CREATE TABLE assessment (
  id TEXT PRIMARY KEY,
  child_id TEXT NOT NULL REFERENCES child(id),
  started_at TEXT NOT NULL,
  completed_at TEXT,
  colour TEXT,
  action TEXT,
  escalated INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'active'
, parent_words TEXT NOT NULL DEFAULT '', rules_version TEXT)""",
    """CREATE TABLE fact (
  assessment_id TEXT NOT NULL REFERENCES assessment(id),
  name TEXT NOT NULL,
  value TEXT NOT NULL,
  source TEXT NOT NULL,
  evidence TEXT NOT NULL DEFAULT '',
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (assessment_id, name)
)""",
    """CREATE TABLE finding (
  assessment_id TEXT NOT NULL REFERENCES assessment(id),
  name TEXT NOT NULL,
  colour TEXT NOT NULL,
  certain INTEGER NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  confidence REAL NOT NULL DEFAULT 1.0,
  weak_signs TEXT NOT NULL DEFAULT ''
)""",
    """CREATE TABLE audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  channel TEXT NOT NULL DEFAULT '',
  sender_id TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL,
  child_id TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT ''
, actor TEXT NOT NULL DEFAULT '', prev_hash TEXT NOT NULL DEFAULT '', hash TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE message (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  assessment_id TEXT,
  direction TEXT NOT NULL,          -- in: from the family; out: from the assistant
  kind TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}',
  at TEXT NOT NULL
)""",
    """CREATE INDEX message_assessment ON message(assessment_id)""",
    """CREATE TABLE hold (
  household_id TEXT PRIMARY KEY,
  at TEXT NOT NULL,
  by TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT ''
, after_id INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT
)""",
    """CREATE TABLE staff (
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
  last_login TEXT
, job_title TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE session (
  token_hash TEXT PRIMARY KEY,
  staff_id TEXT NOT NULL REFERENCES staff(id),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
)""",
    """CREATE TABLE conversation (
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
)""",
    """CREATE TABLE enrolment (
  phone TEXT PRIMARY KEY,
  mr_number TEXT NOT NULL,
  otp_hash TEXT,
  otp_expires_at TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  enrolled_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  verified_at TEXT
, consent TEXT, consent_at TEXT)""",
    """CREATE TABLE seen_message (
  id TEXT PRIMARY KEY,
  at TEXT NOT NULL
)""",
    """CREATE TABLE checkin (
  id TEXT PRIMARY KEY,
  assessment_id TEXT NOT NULL,
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  child_id TEXT NOT NULL,
  due_at TEXT NOT NULL,
  -- scheduled | sent | answered | staff_call | unanswered | cancelled
  status TEXT NOT NULL DEFAULT 'scheduled',
  questions TEXT NOT NULL,
  answers TEXT NOT NULL DEFAULT '{}',
  outcome TEXT,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  sent_at TEXT,
  answered_at TEXT
)""",
    """CREATE INDEX idx_checkin_due ON checkin(status, due_at)""",
    """CREATE TABLE household_phone (
  phone TEXT PRIMARY KEY,
  household_id TEXT NOT NULL,
  relation TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
)""",
    """CREATE TABLE alert (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  kind TEXT NOT NULL,
  level TEXT NOT NULL DEFAULT 'warn',
  title TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  assessment_id TEXT,
  child_id TEXT,
  sender_id TEXT NOT NULL DEFAULT '',
  key TEXT UNIQUE,
  seen_at TEXT,
  seen_by TEXT NOT NULL DEFAULT ''
, for_role TEXT NOT NULL DEFAULT '', for_staff TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE doctor_chat (
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  by TEXT NOT NULL,
  until TEXT NOT NULL,
  PRIMARY KEY (channel, sender_id)
)""",
    """CREATE TABLE pause_all (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  at TEXT NOT NULL,
  by TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT ''
)""",
    """CREATE TABLE unavailable_notice (
  kind TEXT NOT NULL,
  since TEXT NOT NULL,
  channel TEXT NOT NULL,
  sender_id TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (kind, since, channel, sender_id)
)""",
    """CREATE TABLE case_assignment (
  assessment_id TEXT PRIMARY KEY,
  assignee_id TEXT NOT NULL,
  assignee_name TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'assigned',
  assigned_by TEXT NOT NULL DEFAULT '',
  assigned_at TEXT NOT NULL,
  escalated_from TEXT NOT NULL DEFAULT '',
  reviewed_by TEXT NOT NULL DEFAULT '',
  reviewed_at TEXT,
  note TEXT NOT NULL DEFAULT ''
)""",
    """CREATE TABLE medicine_course (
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
)""",
    """CREATE TABLE medicine_prompt (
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
)""",
    """CREATE INDEX idx_medicine_course_case ON medicine_course(assessment_id)""",
    """CREATE INDEX idx_medicine_prompt_due ON medicine_prompt(status, due_at)""",
    """CREATE INDEX idx_medicine_prompt_course ON medicine_prompt(course_id)""",
    """CREATE INDEX idx_child_household ON child(household_id)""",
    """CREATE INDEX idx_assessment_child ON assessment(child_id, started_at)""",
    """CREATE TABLE access_policy (
             version INTEGER PRIMARY KEY AUTOINCREMENT,
             policy TEXT NOT NULL,                 -- JSON, in the shape of config/access.yaml
             changed_by TEXT NOT NULL DEFAULT '',
             changed_at TEXT NOT NULL,
             note TEXT NOT NULL DEFAULT ''
           )""",
    """CREATE TABLE family_signin (
             phone TEXT PRIMARY KEY,
             failures INTEGER NOT NULL DEFAULT 0,
             locked_until TEXT
           )""",
    """CREATE TABLE doctor_review (
             assessment_id TEXT PRIMARY KEY REFERENCES assessment(id),
             colour TEXT,
             findings TEXT NOT NULL DEFAULT '',
             by_name TEXT NOT NULL,
             at TEXT NOT NULL,
             outcome TEXT
           )""",
    """CREATE TABLE child_access (
               child_id TEXT PRIMARY KEY,
               otp_hash TEXT,
               otp_expires_at TEXT,
               verified_at TEXT,
               issued_by TEXT NOT NULL DEFAULT '',
               issued_at TEXT NOT NULL
           )""",
    """CREATE TABLE child_mr (
               child_id TEXT NOT NULL,
               mr TEXT NOT NULL,
               added_by TEXT NOT NULL DEFAULT '',
               added_at TEXT NOT NULL,
               PRIMARY KEY (child_id, mr)
           )""",
    """CREATE INDEX idx_child_mr_mr ON child_mr(mr)""",
    """CREATE TABLE child_link (
               child_id TEXT PRIMARY KEY,
               same_as TEXT NOT NULL,
               linked_by TEXT NOT NULL DEFAULT '',
               linked_at TEXT NOT NULL
           )""",
    """CREATE TABLE announcement (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               kind TEXT NOT NULL,
               text TEXT NOT NULL,
               audience TEXT NOT NULL,
               audience_label TEXT NOT NULL DEFAULT '',
               sent_by TEXT NOT NULL,
               sent_at TEXT NOT NULL
           )""",
    """CREATE TABLE announcement_delivery (
               announcement_id INTEGER NOT NULL,
               phone TEXT NOT NULL,
               channel TEXT NOT NULL DEFAULT '',
               status TEXT NOT NULL,
               PRIMARY KEY (announcement_id, phone)
           )""",
    """CREATE TABLE family_language (
               phone TEXT PRIMARY KEY,
               language TEXT NOT NULL,
               chosen_at TEXT NOT NULL
           , read_aloud INTEGER)""",
    """CREATE TABLE api_key (
               id TEXT PRIMARY KEY,
               name TEXT NOT NULL,
               key_hash TEXT NOT NULL UNIQUE,
               created_by TEXT NOT NULL DEFAULT '',
               created_at TEXT NOT NULL,
               revoked_at TEXT,
               last_used_at TEXT
           )""",
    """CREATE INDEX api_key_hash ON api_key (key_hash)""",
    """CREATE TABLE family_session (
             token_hash TEXT PRIMARY KEY,
             phone TEXT NOT NULL,
             created_at TEXT NOT NULL,
             expires_at TEXT NOT NULL
           )""",
    "CREATE INDEX family_session_phone ON family_session (phone)",
    """CREATE TABLE push_subscription (
             endpoint TEXT PRIMARY KEY,
             phone TEXT NOT NULL,
             p256dh TEXT NOT NULL,
             auth TEXT NOT NULL,
             created_at TEXT NOT NULL
           )""",
    "CREATE INDEX push_subscription_phone ON push_subscription (phone)",
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in STATEMENTS:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    db = op.get_bind()
    for table in (
        "push_subscription",
        "family_session",
        "api_key",
        "family_language",
        "announcement_delivery",
        "announcement",
        "child_link",
        "child_mr",
        "child_access",
        "doctor_review",
        "family_signin",
        "access_policy",
        "medicine_prompt",
        "medicine_course",
        "case_assignment",
        "unavailable_notice",
        "pause_all",
        "doctor_chat",
        "alert",
        "household_phone",
        "checkin",
        "seen_message",
        "enrolment",
        "conversation",
        "session",
        "staff",
        "outbox",
        "hold",
        "message",
        "audit",
        "finding",
        "fact",
        "assessment",
        "child",
        "household",
    ):
        db.exec_driver_sql(f"DROP TABLE {table}")
