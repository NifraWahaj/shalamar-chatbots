"""${message}

Revision: ${up_revision}
Follows:  ${down_revision | comma,n}
Created:  ${create_date}
"""

from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else 'op.execute("...")  # SQL: ALTER TABLE ... ADD COLUMN ..., CREATE TABLE ..., UPDATE ...'}


def downgrade() -> None:
    ${downgrades if downgrades else 'raise NotImplementedError("restore the backup taken before upgrading")'}
