"""
What is kept with each check for comparison:

    the parent's own words   the answer to the opening question, recorded only (never part of
                             the result), kept on the assessment
    the chatbot's result     the colour the IMNCI rules gave
    the doctor's own triage  pink, yellow or green as the doctor judged it on seeing the child,
                             and what they found, entered on the case

Entering the doctor's part needs review_cases; every save is in the Audit Log with what changed.
"""

from __future__ import annotations

from shalamar import permissions

COLOURS = ("pink", "yellow", "green")
# What happened at the hospital: for checking the chatbot against real outcomes.
OUTCOMES = ("admitted", "sent_home", "referred")


def view(store, user: dict, case_id: str) -> dict:
    row = store.db.execute("SELECT colour, state FROM assessment WHERE id=?", (case_id,)).fetchone()
    review = store.doctor_review(case_id)
    return {
        "parent_words": store.parent_words(case_id),
        "chatbot": row["colour"] if row and row["state"] == "complete" else None,
        "doctor": (
            {
                "colour": review["colour"],
                "findings": review["findings"],
                "outcome": review.get("outcome"),
                "by": review["by_name"],
                "at": review["at"],
            }
            if review
            else None
        ),
        "can_enter": permissions.has(user, "review_cases"),
    }


def save(store, user: dict, case_id: str, colour: str | None, findings: str, outcome: str | None = None) -> dict:
    if not permissions.has(user, "review_cases"):
        return {"error": "Only doctors can enter the doctor's triage and findings."}
    colour = colour or None
    if colour is not None and colour not in COLOURS:
        return {"error": "Choose emergency (pink), seen today (yellow) or home care (green)."}
    outcome = outcome or None
    if outcome is not None and outcome not in OUTCOMES:
        return {"error": "Choose admitted, treated and sent home, or referred elsewhere."}
    findings = (findings or "").strip()
    if colour is None and not findings and outcome is None:
        return {"error": "Choose the doctor's triage or write what was found."}
    before = store.doctor_review(case_id) or {}
    store.set_doctor_review(case_id, colour, findings, user["name"], outcome)
    row = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (case_id,)).fetchone()
    store.audit(
        "doctor_findings",
        child_id=row["child_id"] if row else "",
        detail=f"{case_id} {before.get('colour') or '-'}->{colour or '-'} by {user['username']}",
    )
    return view(store, user, case_id)
