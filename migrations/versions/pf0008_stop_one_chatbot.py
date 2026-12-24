"""A chatbot stopped for a family, or paused for every family, on its own: `hold` and `pause` say which
programme's. A family stopped before stays stopped for every chatbot it is registered for, and a
pause for everyone stays one.

Revision: pf0008
Follows:  pf0007
Created:  2026-12-24"""

from alembic import op

revision = "pf0008"
down_revision = "pf0007"
branch_labels = None
depends_on = None

UPGRADE = [
    # The numbers of each family: those linked to it, and the one it was first made for.
    """
    CREATE TEMP TABLE family_phone AS
    SELECT household_id, phone FROM household_phone
    UNION
    SELECT id, sender_id FROM household
     WHERE channel = 'phone' AND sender_id NOT IN (SELECT phone FROM household_phone)
    """,
    # The programmes of each family: those of its numbers' registrations, a comma-separated list.
    """
    CREATE TEMP TABLE family_programme AS
    WITH RECURSIVE one(household_id, programme, rest) AS (
      SELECT p.household_id, '', e.programmes || ',' FROM enrolment e JOIN family_phone p ON p.phone = e.phone
      UNION
      SELECT household_id, substr(rest, 1, instr(rest, ',') - 1), substr(rest, instr(rest, ',') + 1)
        FROM one WHERE rest != ''
    )
    SELECT DISTINCT household_id, programme FROM one WHERE programme != ''
    """,
    "ALTER TABLE hold RENAME TO hold_before",
    """
    CREATE TABLE hold (
      household_id TEXT NOT NULL,
      programme TEXT NOT NULL,
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT '',
      after_id INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY (household_id, programme)
    )
    """,
    """INSERT INTO hold (household_id, programme, at, by, note, after_id)
        SELECT h.household_id, f.programme, h.at, h.by, h.note, h.after_id
          FROM hold_before h JOIN family_programme f ON f.household_id = h.household_id""",
    """
    CREATE TABLE pause (
      programme TEXT PRIMARY KEY,
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      reason TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT ''
    )
    """,
    "INSERT INTO pause (programme, at, by, reason, note) SELECT '', at, by, reason, note FROM pause_all",
    "DROP TABLE pause_all",
    "ALTER TABLE unavailable_notice RENAME TO notice_before",
    """
    CREATE TABLE unavailable_notice (
      kind TEXT NOT NULL,
      since TEXT NOT NULL,
      channel TEXT NOT NULL,
      sender_id TEXT NOT NULL,
      programme TEXT NOT NULL,
      at TEXT NOT NULL,
      PRIMARY KEY (kind, since, channel, sender_id, programme)
    )
    """,
    """INSERT INTO unavailable_notice (kind, since, channel, sender_id, programme, at)
        SELECT n.kind, n.since, n.channel, n.sender_id, f.programme, n.at
          FROM notice_before n JOIN family_phone p ON p.phone = n.sender_id
          JOIN family_programme f ON f.household_id = p.household_id""",
    "DROP TABLE notice_before",
    "DROP TABLE hold_before",
    "DROP TABLE family_programme",
    "DROP TABLE family_phone",
]

DOWNGRADE = [
    "ALTER TABLE hold RENAME TO hold_after",
    """
    CREATE TABLE hold (
      household_id TEXT PRIMARY KEY,
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT '',
      after_id INTEGER NOT NULL DEFAULT 0
    )
    """,
    """INSERT OR IGNORE INTO hold (household_id, at, by, note, after_id)
       SELECT household_id, at, by, note, after_id FROM hold_after ORDER BY at""",
    "DROP TABLE hold_after",
    """
    CREATE TABLE pause_all (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      at TEXT NOT NULL,
      by TEXT NOT NULL DEFAULT '',
      reason TEXT NOT NULL DEFAULT '',
      note TEXT NOT NULL DEFAULT ''
    )
    """,
    """INSERT INTO pause_all (id, at, by, reason, note)
       SELECT 1, at, by, reason, note FROM pause ORDER BY programme LIMIT 1""",
    "DROP TABLE pause",
    "ALTER TABLE unavailable_notice RENAME TO notice_after",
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
    """INSERT OR IGNORE INTO unavailable_notice (kind, since, channel, sender_id, at)
       SELECT kind, since, channel, sender_id, at FROM notice_after""",
    "DROP TABLE notice_after",
]


def upgrade() -> None:
    db = op.get_bind()
    for statement in UPGRADE:
        db.exec_driver_sql(statement)


def downgrade() -> None:
    """One stop or pause becomes one of every chatbot: never fewer families stopped than before."""
    db = op.get_bind()
    for statement in DOWNGRADE:
        db.exec_driver_sql(statement)
