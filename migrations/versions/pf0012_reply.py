"""Every chatbot reply is written down with the answer it belongs to, and crossed off once it is sent:
one the service was stopped before sending goes when it starts again (src/shalamar/router.py).

Revision: pf0012
Follows:  pf0011
Created:  2026-12-24"""

from alembic import op

revision = "pf0012"
down_revision = "pf0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE reply (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            channel    TEXT NOT NULL,
            sender_id  TEXT NOT NULL,
            programme  TEXT NOT NULL DEFAULT '',
            message_id TEXT NOT NULL DEFAULT '',
            case_ref   TEXT,
            token      TEXT NOT NULL DEFAULT '',
            items      TEXT NOT NULL,
            sent       INTEGER NOT NULL DEFAULT 0,
            at         TEXT NOT NULL
        )""")
    op.execute("CREATE INDEX reply_family ON reply (channel, sender_id)")


def downgrade() -> None:
    op.execute("DROP TABLE reply")
