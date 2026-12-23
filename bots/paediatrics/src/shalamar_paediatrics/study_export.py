"""
Case data, de-identified: one row per check, for evaluating the chatbot. Identifiers are
replaced by a study code before any data is used for analysis.

Each row has a study code instead of the child, and no name, phone number, MR number, date of
birth, address or free text from the family. What it keeps:

    study_code, check_number   K001, K002 ... per child (in the order children were added), and
                               the child's 1st, 2nd ... check
    age_months                 the child's age at the check
    channel, language, read_aloud   whatsapp or the web app; the family's language and voice notes
    finished, minutes          whether the check reached a result, and how long it took
    chatbot_result, findings   the colour the IMNCI rules gave, and the classifications behind it
    rules_version              the rulebook that result was decided under (blank: before versions)
    doctor_result, doctor_findings
                               the doctor's own triage and what they found, entered on the case
                               (staff are asked not to write names there)
    hospital_outcome           admitted / sent_home / referred, as the doctor recorded it
    checkin_status, checkin_outcome
                               the follow-up check-in, if one was sent
    one column per question    the parent's answer (yes / no / not sure / a number), blank if not asked

Left out on purpose: the parent's own opening words (free text that can hold names), dates
and times (only the duration).
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime

from shalamar_paediatrics.description import PROGRAMME

_FIXED = [
    "study_code",
    "check_number",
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
]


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


def _withdrawn(store, household: str) -> bool:
    """Whether staff withdrew this family from the study (any of its numbers)."""
    numbers = [p["phone"] for p in store.family_phones(household)]
    contact = store.household_contact(household)
    numbers += [contact[1]] if contact else []
    return any(store.consent(n, PROGRAMME) == "withdrawn" for n in numbers)


def rows(store, sign_names: list[str]) -> list[dict]:
    db = store.db
    codes: dict[str, str] = {}
    for i, r in enumerate(db.execute("SELECT id FROM child ORDER BY created_at, id").fetchall(), 1):
        codes[r["id"]] = f"K{i:03d}"
    out = []
    counts: dict[str, int] = {}
    for a in db.execute(
        """SELECT a.id, a.child_id, a.started_at, a.completed_at, a.colour, a.state, a.rules_version,
                  c.household_id
           FROM assessment a JOIN child c ON c.id = a.child_id
           ORDER BY a.started_at, a.id"""
    ).fetchall():
        counts[a["child_id"]] = counts.get(a["child_id"], 0) + 1
        facts = {
            f["name"]: f["value"] for f in db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (a["id"],))
        }
        # The language the household's own number chose, and whether it asked for voice notes.
        phone = (store.household_contact(a["household_id"]) or ("", ""))[1]
        if _withdrawn(store, a["household_id"]):
            continue  # the family asked to stop taking part: left out from then on
        language, aloud = store.family_language(phone), store.family_read_aloud(phone)
        review = db.execute("SELECT * FROM doctor_review WHERE assessment_id=?", (a["id"],)).fetchone()
        checkin = db.execute(
            "SELECT status, outcome FROM checkin WHERE assessment_id=? ORDER BY created_at DESC LIMIT 1", (a["id"],)
        ).fetchone()
        findings = [f["name"] for f in db.execute("SELECT name FROM finding WHERE assessment_id=?", (a["id"],))]
        # How the family reached us for this check (whatsapp or the web app), from their own messages;
        # the household's own channel is only how it is identified (by phone).
        channel = store.first_contact(a["id"], from_family=True)
        age = facts.get("age_months")
        row = {
            "study_code": codes.get(a["child_id"], ""),
            "check_number": counts[a["child_id"]],
            "age_months": _answer(age) if age is not None else "",
            "channel": channel[0] if channel else "",
            "language": language or "",
            "read_aloud": "" if aloud is None else ("yes" if aloud else "no"),
            "finished": "yes" if a["state"] == "complete" else "no",
            "minutes": _minutes(a["started_at"], a["completed_at"]),
            "chatbot_result": a["colour"] or "" if a["state"] == "complete" else "",
            "rules_version": (a["rules_version"] or "") if a["state"] == "complete" else "",
            "findings": "; ".join(findings),
            "doctor_result": (review["colour"] or "") if review else "",
            "doctor_findings": (review["findings"] or "") if review else "",
            "hospital_outcome": (review["outcome"] or "") if review else "",
            "checkin_status": checkin["status"] if checkin else "",
            "checkin_outcome": (checkin["outcome"] or "") if checkin else "",
        }
        for name, value in facts.items():
            if name != "age_months":
                row[name] = _answer(value)
        out.append(row)
    return out


def to_csv(store, sign_names: list[str]) -> str:
    buf = io.StringIO()
    data = rows(store, sign_names)
    seen = {k for r in data for k in r} - set(_FIXED)
    # The questions in rulebook order, then anything else recorded (e.g. answers kept under
    # another name), so a column is never lost.
    names = [s for s in sign_names if s in seen] + sorted(seen - set(sign_names))
    w = csv.DictWriter(buf, fieldnames=_FIXED + names, restval="")
    w.writeheader()
    w.writerows(data)
    return "﻿" + buf.getvalue()  # the byte-order mark lets Excel read it right
