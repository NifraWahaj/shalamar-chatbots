"""A chatbot's research study: the doctor's own triage and findings on each case, and the
de-identified case data to evaluate the chatbot by. For a chatbot that declares its study
(`Description.study`, plug.Study), which it does only once that study has its ethics approval.

On a case, next to the chatbot's result, a doctor (review_cases) enters after seeing the patient:
the triage they would have given (one of the chatbot's own outcomes), what happened at the hospital
(from the chatbot's list, if it has one) and what they found. Every save is in the Audit Log.

The case data is a file for each chatbot, one row a case. The platform writes:

    study_code, check_number     K001, K002 ... for each patient, given once and never given to
                                 another, and which of the patient's cases it is
    doctor_result, doctor_findings, hospital_outcome
                                 as the doctor entered them (staff are asked not to write names)

and the chatbot the rest, in the columns it declares. It gives them by an optional hook,
`study_rows() -> list[dict]`, oldest first: each case's `ref`, whose it is (`household` or `phone`,
and `subject_ref` where a family has more than one patient) and its `values` by column. Never a
name, a number, a date or the family's own words. What the platform can tell is one of those
(`_problem`) stops the download, so that a file never goes out with it or with a case missing.

A family withdrawn from the study, or who has since said no to it, is left out.

`study_case(ref) -> {"opening", "outcome"}` (optional) gives the box the family's opening words and
the case's result; without it, the result is that of its `case`.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from typing import Any

from shalamar import cases, permissions, plug, sources
from shalamar.audit_log import plain_text

log = logging.getLogger(__name__)
LEFT = ("withdrawn", "declined")
VALUE_MAX = 300
# A phone number or longer, or a date: nothing a study row may hold.
_IDENTIFIES = re.compile(r"\d(?:[ -]?\d){9,}|\b\d{4}-\d{2}-\d{2}\b")


def _study(described: plug.Description) -> plug.Study:
    if described.study is None:
        raise ValueError(f"{described.programme} has no study")
    return described.study


def view(store: Any, calls: plug.Calls, described: plug.Description, user: dict, case: cases.Case) -> dict:
    """The box on the case page. Raises plug.Calls.Failed if the chatbot fails."""
    study = _study(described)
    found = store.doctor_finding(case.programme, case.ref)
    if calls.has(case.programme, "study_case"):
        said = calls(case.programme, "study_case", case.ref) or {}
    else:
        row = calls(case.programme, "case", case.ref) if calls.has(case.programme, "case") else None
        said = {"outcome": row.get("outcome")} if isinstance(row, dict) and row.get("state") == "finished" else {}
    hospital = [{"id": k, "label": v} for k, v in study.hospital.items()]
    return {
        "opening": str(said["opening"] or "") if "opening" in said else None,
        "chatbot": sources.outcome(described, said.get("outcome")),
        "doctor": {
            "outcome": sources.outcome(described, found["outcome"]),
            "findings": found["findings"],
            "hospital": next((h for h in hospital if h["id"] == found["hospital"]), None),
            "by": found["by_name"],
            "at": found["at"],
        }
        if found
        else None,
        "outcomes": [sources.outcome(described, o.id) for o in described.outcomes],
        "hospital": hospital,
        "can_enter": permissions.has(user, "record_findings"),
    }


def save(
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
    study = _study(described)
    if not permissions.has(user, "record_findings"):
        return {"error": "Only doctors can enter clinician triage and findings.", "refused": True}
    labels = {o.id: o.label for o in described.outcomes}
    outcome, hospital, findings = outcome or None, hospital or None, (findings or "").strip()
    if outcome is not None and outcome not in labels:
        return {"error": f"Choose one of: {', '.join(labels.values())}."}
    if hospital is not None and hospital not in study.hospital:
        return {"error": f"Choose one of: {', '.join(study.hospital.values())}."}
    if not (outcome or hospital or findings):
        return {"error": "Choose the clinician triage or enter the findings."}
    where = cases.reach(store, calls, case)
    if where is None:
        return {"error": "This case is no longer available."}
    before = store.doctor_finding(case.programme, case.ref) or {}
    store.set_doctor_finding(
        case.programme,
        case.ref,
        household=where.household,
        outcome=outcome,
        findings=findings,
        hospital=hospital,
        by=user["name"],
    )
    was, now = labels.get(before.get("outcome") or ""), labels.get(outcome or "")
    said = now or ("triage cleared" if was else "findings only")
    store.audit(
        "doctor_findings",
        subject=cases.subject(calls, case),
        detail=f"{case.number} {case.programme} {said}" + (f" (was {was})" if was and now and was != now else ""),
        actor=user["username"],
        home=where.household,
    )
    return view(store, calls, described, user, case)


def export(store: Any, calls: plug.Calls, described: plug.Description) -> dict:
    """The case data as a spreadsheet (`csv`) and how many cases it holds; or `error`, if the chatbot
    gave something that may not be in it. Raises plug.Calls.Failed if the chatbot fails."""
    programme, study = described.programme, _study(described)
    rows = calls(programme, "study_rows") if calls.has(programme, "study_rows") else []
    for row in rows:
        if problem := _problem(row, study):
            log.error("study data not in the agreed shape", extra={"bot": programme, "detail": problem})
            return {"error": f"Not downloaded: the {described.name} chatbot gave case data it should not ({problem})."}
    kept = [(row, home) for row in rows if (home := _taking_part(store, programme, row))]
    whose = [(str(row.get("subject_ref") or home), home) for row, home in kept]
    codes = store.study_codes(programme, whose)
    counts: dict[str, int] = {}
    buf = io.StringIO()
    names = ["study_code", "check_number", *study.columns]
    w = csv.DictWriter(buf, fieldnames=names + [c for c in plug.STUDY_DOCTOR if c not in names], restval="")
    w.writeheader()
    for (row, _), (subject, _) in zip(kept, whose, strict=True):
        counts[subject] = counts.get(subject, 0) + 1
        found = store.doctor_finding(programme, str(row["ref"])) or {}
        doctor = found.get("outcome") or ""
        w.writerow(
            {
                "study_code": f"K{codes[subject]:03d}",
                "check_number": counts[subject],
                "doctor_result": study.written.get(doctor, doctor),
                "doctor_findings": plain_text(found.get("findings")),
                "hospital_outcome": found.get("hospital") or "",
                **{k: _shown(v) for k, v in row["values"].items()},
            }
        )
    return {"csv": "\ufeff" + buf.getvalue(), "cases": len(kept)}  # the byte-order mark is for Excel


def _shown(value: Any) -> str:
    return ("yes" if value else "no") if isinstance(value, bool) else plain_text(value)


def _problem(row: Any, study: plug.Study) -> str | None:
    """Why this row may not be in the file, or None. Never quotes a value."""
    if not isinstance(row, dict) or not isinstance(row.get("values"), dict) or not row.get("ref"):
        return "a row without its ref or values"
    if not (row.get("household") or row.get("phone")):
        return "a row that does not say whose it is"
    allowed = set(study.columns) - set(plug.STUDY_DOCTOR)
    if extra := set(row["values"]) - allowed:
        return f"columns it does not declare: {', '.join(sorted(map(str, extra)))}"
    for column, value in row["values"].items():
        if value is not None and not isinstance(value, (str, int, float)):
            return f"{column} is not a plain value"
        if isinstance(value, str) and (len(value) > VALUE_MAX or "\n" in value):
            return f"{column} is longer than a short answer"
        if isinstance(value, (str, int)) and _IDENTIFIES.search(str(value)):
            return f"{column} holds a number or a date"
    return None


def _taking_part(store: Any, programme: str, row: dict) -> str | None:
    """The row's family (their household), or None if they are out of the study: the case's own number
    has not said yes to the study, or has since said no to the chatbot, or any of their numbers was
    withdrawn. Anything but a yes leaves them out."""
    phone = str(row.get("phone") or "")
    home = str(row.get("household") or store.family_of("whatsapp", phone))
    if not home:
        return None  # no longer on record
    contact = store.household_contact(home)
    own = store.first_contact(str(row["ref"]), programme) or contact or ("", phone)
    numbers = {p["phone"] for p in store.family_phones(home)} | {n for n in (phone, contact and contact[1]) if n}
    if any(store.consent(n, programme) == "withdrawn" for n in numbers):
        return None
    if store.consent(own[1], programme) in LEFT or store.study(own[1], programme) is not True:
        return None
    return home
