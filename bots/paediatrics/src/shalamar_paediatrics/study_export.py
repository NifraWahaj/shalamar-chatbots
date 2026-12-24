"""
Its de-identified case data: one row per check, for evaluating the chatbot. The platform makes the
file (src/shalamar/study.py): it gives each child a study code, leaves out families who left the
study and adds the doctor's own triage. What the Paediatrics chatbot gives for each check:

    age_months                 the child's age at the check
    channel, language, read_aloud   whatsapp or the web app; the family's language and voice notes
    finished, minutes          whether the check reached a result, and how long it took
    chatbot_result, findings   the colour the IMNCI rules gave, and the classifications behind it
    rules_version              the rulebook that result was decided under (blank: before versions)
    checkin_status, checkin_outcome
                               the follow-up check-in, if one was sent
    one column per question    the parent's answer (yes / no / not sure / a number), blank if not asked

Left out on purpose: the parent's own opening words (free text that can hold names), dates
and times (only the duration).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


def columns(sign_names: list[str]) -> tuple[str, ...]:
    """The file's columns, the doctor's (the platform's) among them, then the questions in rulebook order."""
    return (
        "age_months",
        "channel",
        "language",
        "read_aloud",
        "finished",
        "minutes",
        "chatbot_result",
        "rules_version",
        "findings",
        "doctor_result",
        "doctor_findings",
        "hospital_outcome",
        "checkin_status",
        "checkin_outcome",
        *(s for s in sign_names if s != "age_months"),
        "immunisation_through",
        "immunisation_up_to_date",
    )


def _minutes(start: str | None, end: str | None) -> str:
    if not start or not end:
        return ""
    try:
        return f"{(datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60:.1f}"
    except ValueError:
        return ""


def _answer(raw: str) -> str:
    """A stored fact as the parent gave it: yes / no / not sure, or the number."""
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        return str(raw)
    if v is True:
        return "yes"
    if v is False:
        return "no"
    if v is None:
        return "not sure"
    return str(v)


def rows(store: Any) -> list[dict]:
    """Every check, oldest first, as the platform asks for them (`study_rows`)."""
    db = store.db
    out = []
    for a in db.execute(
        """SELECT a.id, a.child_id, a.started_at, a.completed_at, a.colour, a.state, a.rules_version,
                  c.household_id
           FROM assessment a JOIN child c ON c.id = a.child_id
           ORDER BY a.started_at, a.id"""
    ).fetchall():
        facts = {
            f["name"]: _answer(f["value"])
            for f in db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (a["id"],))
        }
        # The language the household's own number chose, and whether it asked for voice notes.
        phone = (store.household_contact(a["household_id"]) or ("", ""))[1]
        aloud = store.family_read_aloud(phone)
        checkin = db.execute(
            "SELECT status, outcome FROM checkin WHERE assessment_id=? ORDER BY created_at DESC LIMIT 1", (a["id"],)
        ).fetchone()
        findings = [f["name"] for f in db.execute("SELECT name FROM finding WHERE assessment_id=?", (a["id"],))]
        # How the family reached us for this check (whatsapp or the web app), from their own messages;
        # the household's own channel is only how it is identified (by phone).
        channel = store.first_contact(a["id"], from_family=True)
        done = a["state"] == "complete"
        out.append(
            {
                "ref": a["id"],
                "household": a["household_id"],
                "subject_ref": a["child_id"],
                "values": {
                    "age_months": "",
                    "channel": channel[0] if channel else "",
                    "language": store.family_language(phone) or "",
                    "read_aloud": aloud,
                    "finished": done,
                    "minutes": _minutes(a["started_at"], a["completed_at"]),
                    "chatbot_result": (a["colour"] or "") if done else "",
                    "rules_version": (a["rules_version"] or "") if done else "",
                    "findings": "; ".join(findings),
                    "checkin_status": checkin["status"] if checkin else "",
                    "checkin_outcome": (checkin["outcome"] or "") if checkin else "",
                    **facts,
                },
            }
        )
    return out
