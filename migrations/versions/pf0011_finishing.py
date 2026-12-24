"""A pause may let the families in the middle of a check finish it first, for an update
(tools/update.py).

Revision: pf0011
Follows:  pf0010
Created:  2026-12-24"""

from alembic import op

revision = "pf0011"
down_revision = "pf0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE pause ADD COLUMN finishing INTEGER NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("ALTER TABLE pause DROP COLUMN finishing")
