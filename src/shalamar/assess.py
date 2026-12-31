"""The Clinician Assessment page: a doctor finds the child they have just examined and records their own
triage, without seeing the chatbot's.

Shalamar's IRB (letter SMDC-IRB/OL/458-2026, 29.12.2026) asks that "the doctor should independently
assess each child without access to the chatbot's recommendation". So this page and its answers
never carry the chatbot's result: no colour, no outcome, no conversation, no reasons, not even
whether the chatbot has finished. Opened, it lists today's patients (Pakistan time); a search gives
the same for those matching. Either way only who the child is (name, age, the case number, the
family number's last four digits), when the case started, and whether a doctor has recorded their
triage yet: what was recorded only to the assessor who recorded it.

Only an account with record_findings (the Study Assessor role) may use it, and only if it holds
nothing that shows a chatbot's result (permissions.SHOWS_RESULTS): such an account is refused here
whatever its roles say, and the Staff and Roles pages refuse to give it one. Only the assessor who
recorded a triage may change it; nobody else edits it anywhere, and the Audit Log keeps each change.
"""

from __future__ import annotations

import logging
from typing import Any

from shalamar import cases, clock, permissions, plug, programmes, staff_actions, study

log = logging.getLogger(__name__)
FOUND_MAX = 20
MR_LOOKUPS = 40  # an MR is on the case page only, so only the newest cases are asked for theirs


def refusal(user: dict) -> str | None:
    """Why this account may not use the page, or None."""
    granted = permissions.of(user)
    if "record_findings" not in granted:
        return "You do not have permission to do this."
    if permissions.unblinding(granted):
        return (
            "This account also has access to chatbot results, so it cannot record clinician assessments. "
            "Ask an administrator to assign the Study Assessor role only."
        )
    return None


def _studies(user: dict) -> list[plug.Description]:
    mine = programmes.of_staff(user)
    return [d for d in programmes.described() if d.programme in mine and d.study is not None]


def _norm(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def find(store: Any, calls: plug.Calls, user: dict, query: str) -> dict:
    """Today's patients, newest first; or, with a search, those matching it: a case number (P-0412,
    or just 412), an MR, the family number (at least its last four digits) or part of the child's
    name. Never the chatbot's result."""
    q = _norm(query)
    today = not q
    if q and len(q) < 2:
        return {"error": "Enter at least two characters."}
    digits = "".join(ch for ch in q if ch.isdigit())
    numeric = bool(digits) and q.replace(" ", "").replace("-", "").lstrip("+").isdigit()
    found: list[dict] = []
    for described in _studies(user):
        programme = described.programme
        if not calls.has(programme, "cases"):
            continue
        rows = [r for r in calls(programme, "cases") or [] if isinstance(r, dict) and r.get("ref")]
        rows.sort(key=lambda r: (str(r.get("started_at") or ""), str(r["ref"])), reverse=True)
        numbers = cases.numbers(store, programme, [str(r["ref"]) for r in reversed(rows)])
        for i, r in enumerate(rows):
            ref = str(r["ref"])
            number = numbers[ref]
            phone = _phone(store, programme, r)
            if today:
                hit = _started_today(r)
            else:
                hit = (
                    q == number.casefold()
                    or (numeric and len(digits) <= 6 and int(digits) == int(number.split("-")[-1]))
                    or (len(q) >= 3 and not numeric and q in _norm(str(r.get("patient") or "")))
                    or (numeric and len(digits) >= 4 and phone.endswith(digits[-10:]))
                    or (i < MR_LOOKUPS and _mr(calls, programme, ref) == q)
                )
            if hit:
                found.append(_shown(store, described, user, r, number, phone))
    found.sort(key=lambda f: f["started_at"], reverse=True)
    return {"found": found if today else found[:FOUND_MAX], "today": today}


def _started_today(r: dict) -> bool:
    try:
        return clock.local(str(r.get("started_at") or "")).date() == clock.today()
    except ValueError:
        return False


def _phone(store: Any, programme: str, r: dict) -> str:
    first = store.first_contact(str(r["ref"]), programme)
    if first:
        return first[1]
    if r.get("phone"):
        return str(r["phone"])
    home = store.household_contact(str(r.get("household") or ""))
    return home[1] if home else ""


def _mr(calls: plug.Calls, programme: str, ref: str) -> str:
    if not calls.has(programme, "case"):
        return ""
    try:
        page = calls(programme, "case", ref)
    except plug.Calls.Failed:
        return ""
    return _norm(str((page or {}).get("mr") or "")) if isinstance(page, dict) else ""


def _shown(store: Any, described: plug.Description, user: dict, r: dict, number: str, phone: str) -> dict:
    """One child as the page shows them: who, and when the case started. Nothing the chatbot decided;
    and what a doctor recorded only to that doctor."""
    done = store.doctor_finding(described.programme, str(r["ref"]))
    return {
        "case_number": number,
        "programme": described.programme,
        "programme_name": described.name,
        "patient": str(r.get("patient") or ""),
        "age": cases.age_text(r.get("age_months")),
        "who": staff_actions.who("whatsapp", phone) if phone else "",
        "relation": store.relation_of(phone) if phone else "",
        "started_at": str(r.get("started_at") or ""),
        "recorded": _recorded(done, user) if done else None,
    }


def _mine(done: dict, user: dict) -> bool:
    """Recorded by this account: by its username, never its name, which another may share."""
    return bool(done.get("by_username")) and done["by_username"] == user["username"]


def _recorded(done: dict, user: dict) -> dict:
    mine = _mine(done, user)
    return {
        "by": done["by_name"],
        "at": done["at"],
        "mine": mine,
        "outcome": done["outcome"] if mine else None,
        "findings": (done["findings"] or "") if mine else "",
        "hospital": done["hospital"] if mine else None,
    }


def forms(user: dict) -> list[dict]:
    """For each of this doctor's chatbots with a study, what they choose from: its results (as
    words, never which one it gave a case) and what may have happened at the hospital."""
    return [
        {
            "programme": d.programme,
            "name": d.name,
            "outcomes": [{"id": o.id, "label": o.label, "colour": o.colour} for o in d.outcomes],
            "hospital": [{"id": k, "label": v} for k, v in d.study.hospital.items()] if d.study else [],
        }
        for d in _studies(user)
    ]


def record(
    store: Any,
    calls: plug.Calls,
    described: plug.Description,
    user: dict,
    case: cases.Case,
    *,
    outcome: str | None,
    findings: str,
    hospital: str | None,
) -> dict:
    """The doctor's own triage. Once recorded, only the doctor who recorded it may change it."""
    if why := refusal(user):
        return {"error": why, "refused": True}
    done = store.doctor_finding(case.programme, case.ref)
    if done and not _mine(done, user):
        return {"error": f"This assessment was recorded by {done['by_name']}. Only they can edit it.", "refused": True}
    entry = study.checked(described, outcome, findings, hospital)
    if "error" in entry:
        return entry
    if failed := study.keep(store, calls, described, user, case, entry, edited=bool(done)):
        return failed
    return {"ok": True, "case_number": case.number}
