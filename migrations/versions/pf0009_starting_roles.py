"""The five starting roles (config/access.yaml), and the permissions that were split. A set of roles
saved on Roles and permissions keeps what each role could do: a role with a permission that was split
gets every part of it. Front desk becomes Registration Officer. Communications is no longer a starting
role: without a saved set, an account that held it loses it, and nothing is given in its place.

Revision: pf0009
Follows:  pf0008
Created:  2026-12-24"""

import json

from alembic import op

revision = "pf0009"
down_revision = "pf0008"
branch_labels = None
depends_on = None

# Each permission that covered two things, and the one now given on its own.
SPLIT = {
    "act_on_cases": "withdraw_family",
    "review_cases": "record_findings",
    "export_audit": "export_study",
    "remove_family": "correct_number",
}
EVERY_PROGRAMME = "all_programmes"  # was every account with the role system_admin
FRONT_DESK, REGISTRATION = "front_desk", "registration_officer"


def _accounts(db, change) -> None:
    for staff_id, held in db.exec_driver_sql("SELECT id, role FROM staff").fetchall():
        now = ",".join(dict.fromkeys(change([r for r in (held or "").split(",") if r])))
        if now != held:
            db.exec_driver_sql("UPDATE staff SET role = ? WHERE id = ?", (now, staff_id))


def _saved_sets(db, grants, old: str, new: str) -> bool:
    """Each saved set with its roles' permissions changed and one role's id renamed; whether there are any."""
    saved = db.exec_driver_sql("SELECT version, policy FROM access_policy").fetchall()
    for version, text in saved:
        policy = json.loads(text)
        renamed = old in policy["roles"] and new not in policy["roles"]
        policy["roles"] = {
            (new if renamed and rid == old else rid): {**role, "grants": grants(rid, role["grants"])}
            for rid, role in policy["roles"].items()
        }
        for job in policy["job_titles"]:
            job["roles"] = [new if renamed and r == old else r for r in job["roles"]]
        db.exec_driver_sql(
            "UPDATE access_policy SET policy = ? WHERE version = ?",
            (json.dumps(policy, ensure_ascii=False, sort_keys=True), version),
        )
    return bool(saved)


def upgrade() -> None:
    db = op.get_bind()

    def split(role: str, grants: list[str]) -> list[str]:
        more = [SPLIT[g] for g in grants if g in SPLIT] + ([EVERY_PROGRAMME] if role == "system_admin" else [])
        return list(dict.fromkeys([*grants, *more]))

    saved = _saved_sets(db, split, FRONT_DESK, REGISTRATION)
    gone = set() if saved else {"communications"}
    _accounts(db, lambda held: [REGISTRATION if r == FRONT_DESK else r for r in held if r not in gone])


def downgrade() -> None:
    db = op.get_bind()
    new = {*SPLIT.values(), EVERY_PROGRAMME}
    _saved_sets(db, lambda role, grants: [g for g in grants if g not in new], REGISTRATION, FRONT_DESK)
    _accounts(db, lambda held: [FRONT_DESK if r == REGISTRATION else r for r in held])
