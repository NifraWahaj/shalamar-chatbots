"""A reply that has gone is kept a while, marked done, so that one WhatsApp later reports as never delivered
can be shown on its case in its own words (src/shalamar/whatsapp.py, `failed_later`).

Revision: pf0013
Follows:  pf0012
Created:  2026-12-24"""

from alembic import op

revision = "pf0013"
down_revision = "pf0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE reply ADD COLUMN done_at TEXT")


def downgrade() -> None:
    op.execute("DELETE FROM reply WHERE done_at IS NOT NULL")
    op.execute("ALTER TABLE reply DROP COLUMN done_at")
