"""An alert names its case (step 5): any programme's, by its case number.

Revision: 0008
Follows:  0007

    alert.case_ref   the case an alert is about: a case number (P-0001), or for an alert from
                     before, the paediatric check's own id (copied from assessment_id), which
                     still opens it.

A downgrade drops the column; a plugged-in chatbot's alerts then no longer link to their case.
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    db.exec_driver_sql("ALTER TABLE alert ADD COLUMN case_ref TEXT")
    db.exec_driver_sql("UPDATE alert SET case_ref = assessment_id WHERE assessment_id IS NOT NULL")


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE alert DROP COLUMN case_ref")
