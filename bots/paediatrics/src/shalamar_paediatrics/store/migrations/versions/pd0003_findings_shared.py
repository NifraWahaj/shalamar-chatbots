"""The doctor's triage and findings are kept by the platform now, with every chatbot's
(migrations/versions/pf0007_study.py): the table that held the children's goes.

Revision: pd0003
Follows:  pd0002
Created:  2026-12-24"""

from alembic import op

revision = "pd0003"
down_revision = "pd0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE doctor_review")


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        CREATE TABLE doctor_review (
          assessment_id TEXT PRIMARY KEY REFERENCES assessment(id),
          colour TEXT,
          findings TEXT NOT NULL DEFAULT '',
          by_name TEXT NOT NULL,
          at TEXT NOT NULL,
          outcome TEXT
        )
        """
    )
