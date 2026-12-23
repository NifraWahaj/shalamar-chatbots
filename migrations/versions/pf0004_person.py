"""The people registered for a chatbot that keeps none of its own (`Description.registers`,
src/shalamar/plug.py): who, on which number, and what staff entered, as the chatbot declared it.

Revision: pf0004
Follows:  pf0003
Created:  2026-12-23"""

from alembic import op

revision = "pf0004"
down_revision = "pf0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE person (
          id TEXT PRIMARY KEY,
          programme TEXT NOT NULL,
          phone TEXT NOT NULL,
          details TEXT NOT NULL DEFAULT '{}',
          added_by TEXT NOT NULL DEFAULT '',
          added_at TEXT NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX person_phone ON person(phone, programme)")


def downgrade() -> None:
    op.execute("DROP TABLE person")
