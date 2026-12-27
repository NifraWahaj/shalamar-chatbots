"""A conversation no longer keeps an age, who is writing, or words sent before the child was named:
only staff add children, so the chatbot asks for none of them.

Revision: pd0005
Follows:  pd0004
Created:  2026-12-24"""

from alembic import op

revision = "pd0005"
down_revision = "pd0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # A test set-up without registration could be left at one of the steps that are gone.
    connection.exec_driver_sql(
        "DELETE FROM conversation WHERE stage IN ('describe', 'confirm_subject', 'naming', 'aging')"
    )
    connection.exec_driver_sql("ALTER TABLE conversation DROP COLUMN pending_age")
    connection.exec_driver_sql("ALTER TABLE conversation DROP COLUMN speaker")
    connection.exec_driver_sql("ALTER TABLE conversation DROP COLUMN opening_text")


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("ALTER TABLE conversation ADD COLUMN pending_age REAL")
    connection.exec_driver_sql("ALTER TABLE conversation ADD COLUMN speaker TEXT")
    connection.exec_driver_sql("ALTER TABLE conversation ADD COLUMN opening_text TEXT NOT NULL DEFAULT ''")
