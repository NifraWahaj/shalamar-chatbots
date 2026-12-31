"""Nothing about patients leaves through the staff pages: the case data and Audit Log downloads are
gone, and the Audit Log shows case numbers and family references only, to everyone. Their three
permissions are taken off every saved set of roles, and the study codes the download gave are dropped.

Revision: pf0016
Follows:  pf0015
Created:  2026-12-31"""

import json

from alembic import op

revision = "pf0016"
down_revision = "pf0015"
branch_labels = None
depends_on = None

GONE = ("export_study", "export_audit", "read_audit_patients")


def upgrade() -> None:
    db = op.get_bind()
    for version, text in db.exec_driver_sql("SELECT version, policy FROM access_policy").fetchall():
        policy = json.loads(str(text))
        for role in policy["roles"].values():
            role["grants"] = [g for g in role["grants"] if g not in GONE]
        db.exec_driver_sql(
            "UPDATE access_policy SET policy = ? WHERE version = ?",
            (json.dumps(policy, ensure_ascii=False, sort_keys=True), version),
        )
    db.exec_driver_sql("DROP TABLE study_code")


def downgrade() -> None:
    # The permissions are not given back: a role gets them again on Roles and permissions.
    op.execute(
        """CREATE TABLE study_code (
          programme TEXT NOT NULL,
          number INTEGER NOT NULL,
          subject TEXT,
          household_id TEXT,
          PRIMARY KEY (programme, number),
          UNIQUE (programme, subject)
        )"""
    )
