"""The sign-ins and notifications of the families' web app, which is not part of this system: nothing
writes or reads either table.

Revision: pd0006
Follows:  pd0005
Created:  2026-12-27"""

from alembic import op

revision = "pd0006"
down_revision = "pd0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("DROP TABLE push_subscription")
    connection.exec_driver_sql("DROP TABLE family_session")


def downgrade() -> None:
    """The tables come back empty: what they held is only in the backup made before the upgrade."""
    connection = op.get_bind()
    connection.exec_driver_sql(
        """
        CREATE TABLE family_session (
          token_hash TEXT PRIMARY KEY,
          phone TEXT NOT NULL,
          created_at TEXT NOT NULL,
          expires_at TEXT NOT NULL
        )
        """
    )
    connection.exec_driver_sql("CREATE INDEX family_session_phone ON family_session (phone)")
    connection.exec_driver_sql(
        """
        CREATE TABLE push_subscription (
          endpoint TEXT PRIMARY KEY,
          phone TEXT NOT NULL,
          p256dh TEXT NOT NULL,
          auth TEXT NOT NULL,
          created_at TEXT NOT NULL
        )
        """
    )
    connection.exec_driver_sql("CREATE INDEX push_subscription_phone ON push_subscription (phone)")
