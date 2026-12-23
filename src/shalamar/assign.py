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


def view(store, user: dict, assessment_id: str) -> dict:
    """The case's assignment, and what this person may do with it."""
    a = store.assignment(assessment_id)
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


def _case(store, assessment_id: str):
    return store.db.execute("SELECT id, child_id FROM assessment WHERE id=?", (assessment_id,)).fetchone()


def _child_label(store, child_id) -> str:
    child = store.get_child(child_id) if child_id else None
    return child.label if child else "a child"


def take(store, user: dict, assessment_id: str) -> dict:
    case = _case(store, assessment_id)
    if case is None:
        return {"error": "No such case."}
    v = view(store, user, assessment_id)
    if not v["can"]["take"]:
        return {"error": "You cannot take this case."}
    store.set_assignment(
        assessment_id,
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
        "case_taken", child_id=case["child_id"], detail=f"{assessment_id} by {user['name']}", actor=user["username"]
    )
    return {"ok": True, **view(store, user, assessment_id)}


def review(store, user: dict, assessment_id: str, note: str = "") -> dict:
    case = _case(store, assessment_id)
    if case is None:
        return {"error": "No such case."}
    if not view(store, user, assessment_id)["can"]["review"]:
        return {"error": "Only the doctor looking after this case can mark it reviewed."}
    note = " ".join((note or "").split())[:300]
    store.set_assignment(
        assessment_id,
        status="reviewed",
        reviewed_by=_label(user),
        reviewed_at=_now(),
        **({"note": note} if note else {}),
    )
    store.audit(
        "case_reviewed",
        child_id=case["child_id"],
        detail=f"{assessment_id} by {user['name']}" + (" {words}" if note else ""),
        words=note,
        actor=user["username"],
    )
    return {"ok": True, **view(store, user, assessment_id)}
