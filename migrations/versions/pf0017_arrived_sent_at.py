"""When WhatsApp says each waiting message was sent, so one family's messages are answered in the order
they were sent, not the order their webhooks happened to be picked up.

Revision: pf0017
Follows:  pf0016
Created:  2026-12-31"""

from alembic import op

revision = "pf0017"
down_revision = "pf0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE arrived ADD COLUMN sent_at INTEGER")


def downgrade() -> None:
    op.execute("ALTER TABLE arrived DROP COLUMN sent_at")
