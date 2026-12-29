"""
Its de-identified case data: one row per check, for evaluating the chatbot. The platform makes the
file (src/shalamar/study.py): it gives each child a study code, leaves out families who left the
study and adds the doctor's own triage. What the Paediatrics chatbot gives for each check:

    age_months                 the child's age at the check
    channel, language, read_aloud   whatsapp; the family's language and voice notes
    finished, minutes          whether the check reached a result, and how long it took
    chatbot_result, findings   the colour the IMNCI rules gave, and the classifications behind it
    rules_version              the rulebook that result was decided under (blank: before versions)
    checkin_status, checkin_outcome
                               the follow-up check-in, if one was sent
    one column per question    the parent's answer (yes / no / not sure / not measured / a number), blank if not asked

Left out on purpose: the parent's own opening words (free text that can hold names), dates
and times (only the duration).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from shalamar_paediatrics.rules.logic import NOT_MEASURED


def _minutes(start: str | None, end: str | None) -> str:
    if not start or not end:
        return ""
    try:
        return f"{(datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60:.1f}"
    except ValueError:
        return ""


def _answer(v: Any) -> str:
    """An answer as the parent gave it: yes / no / not sure, or the number."""
    if v is True:
        return "yes"
    if v is False:
        return "no"
    if v is None:
        return "not sure"
    return str(v)


def rows(store: Any) -> list[dict[str, Any]]:
    """Every check, oldest first, as the platform asks for them (`study_rows`)."""
    out = []
    for a in store.study_assessments():
        sources = store.sources(a["id"])
        facts = {
            name: "not measured" if sources.get(name) == NOT_MEASURED else _answer(value)
            for name, value in store.facts(a["id"]).items()
        }
        # The language the household's own number chose, and whether it asked for voice notes.
        phone = (store.household_contact(a["household_id"]) or ("", ""))[1]
        aloud = store.family_read_aloud(phone)
        checkins = store.checkins_for(a["id"])
        checkin = checkins[-1] if checkins else None
        # How the family reached us for this check, from their own messages;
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
                    "findings": "; ".join(store.findings(a["id"])),
                    "checkin_status": checkin["status"] if checkin else "",
                    "checkin_outcome": (checkin["outcome"] or "") if checkin else "",
                    **facts,
                },
            }
        )
    return out
