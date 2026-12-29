"""Each number's answer to a chatbot's study question, apart from its consent to use the chatbot.

Revision: pf0015
Follows:  pf0014
Created:  2026-12-29"""

from alembic import op

revision = "pf0015"
down_revision = "pf0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE consent ADD COLUMN study INTEGER")
    op.execute("ALTER TABLE consent ADD COLUMN study_at TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE consent DROP COLUMN study_at")
    op.execute("ALTER TABLE consent DROP COLUMN study")
