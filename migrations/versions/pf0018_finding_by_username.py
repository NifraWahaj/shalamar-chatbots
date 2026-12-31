"""Who recorded a clinician assessment, by their username as well as their name: only the doctor who
recorded it may edit it (src/shalamar/assess.py), and two staff may share a name. An existing row
takes the username of the one staff account with its name, if exactly one has it; otherwise none, and
then nobody can edit it.

Revision: pf0018
Follows:  pf0017
Created:  2026-12-31"""

from alembic import op

revision = "pf0018"
down_revision = "pf0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE doctor_finding ADD COLUMN by_username TEXT NOT NULL DEFAULT ''")
    op.execute(
        """UPDATE doctor_finding SET by_username = (SELECT username FROM staff WHERE staff.name = doctor_finding.by_name)
           WHERE (SELECT COUNT(*) FROM staff WHERE staff.name = doctor_finding.by_name) = 1"""
    )


def downgrade() -> None:
    op.execute("ALTER TABLE doctor_finding DROP COLUMN by_username")
