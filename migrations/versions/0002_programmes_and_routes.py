"""Which programmes each number is registered for, and which chatbot each number is talking to.

Revision: 0002
Follows:  0001

    enrolment.programmes   the programmes this number may use, comma-separated
                           ("paediatrics", "diabetes"); numbers registered before this are paediatrics
    route                  per number: the chatbot its messages go to, whether the menu is waiting
                           for a choice, when it last wrote, and whether that chatbot's check ended
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    cols = {r[1] for r in db.exec_driver_sql("PRAGMA table_info(enrolment)").fetchall()}
    if "programmes" not in cols:
        db.exec_driver_sql("ALTER TABLE enrolment ADD COLUMN programmes TEXT NOT NULL DEFAULT 'paediatrics'")
    db.exec_driver_sql(
        """CREATE TABLE IF NOT EXISTS route (
  phone TEXT PRIMARY KEY,
  bot TEXT,
  menu_open INTEGER NOT NULL DEFAULT 0,
  finished INTEGER NOT NULL DEFAULT 0,
  last_at TEXT NOT NULL
)"""
    )


def downgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("DROP TABLE IF EXISTS route")
    db.exec_driver_sql("ALTER TABLE enrolment DROP COLUMN programmes")
