"""Sign-up belongs to the platform (step 3): every programme's codes in one table, and a consent
for each programme a number uses.

Revision: 0005
Follows:  0004

    access_code   every programme's sign-in codes: one per subject (a child, for paediatrics),
                  only as a hash, with the number it was given for. The children's codes
                  (child_access) move here, each with the family's first number (child_access did
                  not say which number a code was given for: a code still waiting from another of
                  the family's numbers stops working, and staff give a new one).
    consent       a number's answer to each programme's consent. The one consent a number gave
                  (enrolment.consent) becomes its consent for paediatrics.
    signup        what the platform asked a number last while signing it up (the language, or a
                  programme's consent), so the answer is read as the answer to that; and whether it
                  was told, under that question, what to do if the family cannot write.

A downgrade puts child_access and enrolment.consent back from the paediatric rows.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql(
        """CREATE TABLE access_code (
  programme TEXT NOT NULL,
  subject TEXT NOT NULL,
  phone TEXT NOT NULL DEFAULT '',
  otp_hash TEXT,
  otp_expires_at TEXT,
  verified_at TEXT,
  issued_by TEXT NOT NULL DEFAULT '',
  issued_at TEXT NOT NULL,
  PRIMARY KEY (programme, subject)
)"""
    )
    db.exec_driver_sql("CREATE INDEX ix_access_code_phone ON access_code(phone)")
    db.exec_driver_sql(
        """INSERT INTO access_code (programme, subject, phone, otp_hash, otp_expires_at, verified_at, issued_by,
                                    issued_at)
           SELECT 'paediatrics', a.child_id,
                  COALESCE((SELECT hp.phone FROM child c JOIN household_phone hp ON hp.household_id = c.household_id
                            WHERE c.id = a.child_id ORDER BY hp.created_at, hp.phone LIMIT 1),
                           (SELECT h.sender_id FROM child c JOIN household h ON h.id = c.household_id
                            WHERE c.id = a.child_id), ''),
                  a.otp_hash, a.otp_expires_at, a.verified_at, a.issued_by, a.issued_at
           FROM child_access a"""
    )
    db.exec_driver_sql("DROP TABLE child_access")

    db.exec_driver_sql(
        """CREATE TABLE consent (
  phone TEXT NOT NULL,
  programme TEXT NOT NULL,
  answer TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (phone, programme)
)"""
    )
    db.exec_driver_sql(
        """INSERT INTO consent (phone, programme, answer, at)
           SELECT phone, 'paediatrics', consent, COALESCE(consent_at, created_at) FROM enrolment
           WHERE consent IS NOT NULL"""
    )
    db.exec_driver_sql("ALTER TABLE enrolment DROP COLUMN consent")
    db.exec_driver_sql("ALTER TABLE enrolment DROP COLUMN consent_at")
    db.exec_driver_sql(
        """CREATE TABLE signup (
  phone TEXT PRIMARY KEY,
  asking TEXT NOT NULL,
  told INTEGER NOT NULL DEFAULT 0,
  at TEXT NOT NULL
)"""
    )
    # A number the paediatric chatbot was asking its language or consent carries on where it was.
    db.exec_driver_sql(
        """INSERT OR IGNORE INTO signup (phone, asking, at)
           SELECT sender_id, CASE stage WHEN 'language' THEN 'language' ELSE 'consent:paediatrics' END, updated_at
           FROM conversation WHERE stage IN ('language', 'consent')"""
    )
    db.exec_driver_sql("DELETE FROM conversation WHERE stage IN ('language', 'consent')")


def downgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("DROP TABLE signup")
    db.exec_driver_sql("ALTER TABLE enrolment ADD COLUMN consent TEXT")
    db.exec_driver_sql("ALTER TABLE enrolment ADD COLUMN consent_at TEXT")
    db.exec_driver_sql(
        """UPDATE enrolment SET
             consent = (SELECT answer FROM consent c WHERE c.phone = enrolment.phone AND c.programme = 'paediatrics'),
             consent_at = (SELECT at FROM consent c WHERE c.phone = enrolment.phone AND c.programme = 'paediatrics')"""
    )
    db.exec_driver_sql("DROP TABLE consent")
    db.exec_driver_sql(
        """CREATE TABLE child_access (
               child_id TEXT PRIMARY KEY,
               otp_hash TEXT,
               otp_expires_at TEXT,
               verified_at TEXT,
               issued_by TEXT NOT NULL DEFAULT '',
               issued_at TEXT NOT NULL
           )"""
    )
    db.exec_driver_sql(
        """INSERT INTO child_access (child_id, otp_hash, otp_expires_at, verified_at, issued_by, issued_at)
           SELECT subject, otp_hash, otp_expires_at, verified_at, issued_by, issued_at FROM access_code
           WHERE programme = 'paediatrics'"""
    )
    db.exec_driver_sql("DROP TABLE access_code")
