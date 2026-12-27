"""That a programme's code was once accepted on a number (pf0002) is no longer kept: while a
replacement code waits, the family gets only the code reply, an emergency's words included,
so nothing reads it.

Revision: pf0010
Follows:  pf0009
Created:  2026-12-24"""

from alembic import op

revision = "pf0010"
down_revision = "pf0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE code_once_accepted")


def downgrade() -> None:
    op.execute(
        """
        CREATE TABLE code_once_accepted (
          phone TEXT NOT NULL,
          programme TEXT NOT NULL,
          at TEXT NOT NULL,
          PRIMARY KEY (phone, programme)
        )
        """
    )
    # Every code accepted and not since replaced.
    op.execute(
        """
        INSERT OR IGNORE INTO code_once_accepted (phone, programme, at)
        SELECT phone, programme, MIN(verified_at) FROM access_code
         WHERE verified_at IS NOT NULL AND phone != '' GROUP BY phone, programme
        """
    )
