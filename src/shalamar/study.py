"""A chatbot's research study: the doctor's own triage and findings on each case, beside the chatbot's
result. For a chatbot that declares its study (`Description.study`, plug.Study), which it does only once
that study has its ethics approval.

On a case, next to the chatbot's result, a doctor (record_findings) enters after seeing the patient:
the triage they would have given (one of the chatbot's own outcomes), what happened at the hospital
(from the chatbot's list, if it has one) and what they found. Every save is in the Audit Log.

Nothing of it leaves through the staff pages. It stays in the database on the server, with each
family's answer to the study question (`consent.study`), for the hospital's IT staff to take out.

`study_case(ref) -> {"opening", "outcome"}` (optional) gives the box the family's opening words and
the case's result; without it, the result is that of its `case`.
"""

from __future__ import annotations

from typing import Any

from shalamar import cases, permissions, plug, sources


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
