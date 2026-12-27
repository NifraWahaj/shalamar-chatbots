"""Each check remembers which version of the questions it was started with, so one left unfinished
across an update that changes them is started again.

Revision: pd0004
Follows:  pd0003
Created:  2026-12-24"""

from alembic import op

revision = "pd0004"
down_revision = "pd0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE assessment ADD COLUMN questions_version TEXT")


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE assessment DROP COLUMN questions_version")
