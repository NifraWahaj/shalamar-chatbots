"""Messages Meta has been told we received and that are not yet dealt with (whatsapp.receive): which,
from whom and when, never what they say. Each row goes as soon as its message is handled; any left
when the service starts were cut off (whatsapp.answer_cut_off).

Revision: pf0005
Follows:  pf0004
Created:  2026-12-23"""

from alembic import op

revision = "pf0005"
down_revision = "pf0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE arrived (
          id TEXT PRIMARY KEY,
          sender_id TEXT NOT NULL,
          at TEXT NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE arrived")
