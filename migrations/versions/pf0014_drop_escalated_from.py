"""Who a case was escalated from is no longer kept: cases are not escalated, so it was always empty.

Revision: pf0014
Follows:  pf0013
Created:  2026-12-27"""

from alembic import op

revision = "pf0014"
down_revision = "pf0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE case_assignment DROP COLUMN escalated_from")


def downgrade() -> None:
    op.execute("ALTER TABLE case_assignment ADD COLUMN escalated_from TEXT NOT NULL DEFAULT ''")
