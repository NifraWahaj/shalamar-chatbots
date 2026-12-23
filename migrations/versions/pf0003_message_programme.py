"""Which chatbot each message was for, so that a message kept before a case is open joins only a case
of the same chatbot. Empty: the platform's own (the menu, a hospital notice), and every message kept
before this migration.

Revision: pf0003
Follows:  pf0002
Created:  2026-12-23"""

from alembic import op

revision = "pf0003"
down_revision = "pf0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE message ADD COLUMN programme TEXT NOT NULL DEFAULT ''")


def downgrade() -> None:
    op.execute("ALTER TABLE message DROP COLUMN programme")
