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
    """Where a case's assignment is kept: by the chatbot's own id for a chatbot whose own case list
    reads it (`Case.logged`: the paediatric chatbot's), else by the case number."""
    return case.ref if case.logged else case.number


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


def take(store, user: dict, case, family: str = "", subject: str = "") -> dict:
    """Any programme's case (src/shalamar/cases.py). In the Audit Log by its case number and
    programme only, filed under who it is about (`subject`, a child) or else its `family`."""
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
        subject=subject,
        detail=f"{case.number} {case.programme} by {user['name']}",
        actor=user["username"],
    )
    return {"ok": True, **view(store, user, case)}


def review(store, user: dict, case, note: str = "", family: str = "", subject: str = "", home: str = "") -> dict:
    """Filed as `take` is; the note is kept in the history of the family, or of `home` (its household)
    when the entry names only the `subject`."""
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
        subject=subject,
        detail=f"{case.number} {case.programme} by {user['name']}" + (" {words}" if note else ""),
        words=note,
        home=home,
        actor=user["username"],
    )
    return {"ok": True, **view(store, user, case)}
