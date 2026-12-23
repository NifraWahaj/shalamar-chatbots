"""
Who is looking after a case: a doctor takes it, so others see who has it, and the doctor who has
it marks it reviewed. Both are in the Audit Log. Who may do each is in config/access.yaml
(permissions take_cases, review_cases).
"""

from __future__ import annotations

from datetime import UTC, datetime

from shalamar import permissions, roles

ACTIONS = {"take": "take_cases", "review": "review_cases"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def can(user: dict, action: str) -> bool:
    """take | review."""
    return permissions.has(user, ACTIONS[action])


def _label(s: dict) -> str:
    j = roles.describe(s.get("job_title", ""))
    return s["name"] + (f" ({j['job_title_short']})" if j["job_title_short"] else "")


def _key(case) -> str:
    """Where a case's assignment is kept: a paediatric check by its own id (as before), another
    programme's case by its case number."""
    from shalamar import programmes

    return case.ref if case.programme == programmes.PAEDIATRICS else case.number


def _child(store, case) -> str:
    row = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (case.ref,)).fetchone()
    return row["child_id"] if row else ""


def view(store, user: dict, case) -> dict:
    """The case's assignment, and what this person may do with it."""
    a = store.assignment(_key(case))
    return {
        "assignment": a,
        "can": {
            "take": can(user, "take") and (not a or a["assignee_id"] != user.get("id")),
            "review": can(user, "review")
            and bool(a)
            and a["status"] != "reviewed"
            and a["assignee_id"] == user.get("id"),
        },
    }


def take(store, user: dict, case, family: str = "") -> dict:
    """Any programme's case (src/shalamar/cases.py). In the Audit Log by its case number and
    programme only."""
    v = view(store, user, case)
    if not v["can"]["take"]:
        return {"error": "You cannot take this case."}
    store.set_assignment(
        _key(case),
        assignee_id=user["id"],
        assignee_name=_label(user),
        status="assigned",
        assigned_by=user["name"],
        assigned_at=_now(),
        escalated_from="",
        reviewed_by="",
        reviewed_at=None,
        note="",
    )
    store.audit(
        "case_taken",
        family=family,
        child_id=_child(store, case),
        detail=f"{case.number} {case.programme} by {user['name']}",
        actor=user["username"],
    )
    return {"ok": True, **view(store, user, case)}


def review(store, user: dict, case, note: str = "", family: str = "") -> dict:
    """`family`: another programme's case's family (its household), whose history keeps the note;
    a paediatric case's is found from its child."""
    if not view(store, user, case)["can"]["review"]:
        return {"error": "Only the doctor looking after this case can mark it reviewed."}
    note = " ".join((note or "").split())[:300]
    store.set_assignment(
        _key(case),
        status="reviewed",
        reviewed_by=_label(user),
        reviewed_at=_now(),
        **({"note": note} if note else {}),
    )
    store.audit(
        "case_reviewed",
        family=family,
        child_id=_child(store, case),
        detail=f"{case.number} {case.programme} by {user['name']}" + (" {words}" if note else ""),
        words=note,
        actor=user["username"],
    )
    return {"ok": True, **view(store, user, case)}
