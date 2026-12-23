"""That a programme's code was once accepted on a number: for answering an emergency while a
replacement code waits (Nifra, 23 Dec 2026). A new code clears `access_code.verified_at`, so this
keeps, apart, only the number, the programme and when its code was first accepted there. It goes
with the family (store.forget_phone).

Revision: pf0002
Follows:  pf0001
Created:  2026-12-23"""

from alembic import op

revision = "pf0002"
down_revision = "pf0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
    # Numbers already in: each code accepted so far counts.
    op.execute(
        """
        INSERT OR IGNORE INTO code_once_accepted (phone, programme, at)
        SELECT phone, programme, MIN(verified_at) FROM access_code
         WHERE verified_at IS NOT NULL AND phone != '' GROUP BY phone, programme
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE code_once_accepted")
