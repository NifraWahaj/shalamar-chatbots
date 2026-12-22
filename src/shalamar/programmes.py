"""
One staff portal for every chatbot on the shared number: the programmes (paediatrics, diabetes),
who sees which, diabetes patients registered at the desk, and the one case list.

Agreed with Nifra on 22 Dec 2026 (step 3a of the integration plan):

- A diabetes patient is registered at Shalamar's diabetes desk by name and MR number, on the
  number they will write from. A number new to the chatbot gets a one-time code for the patient,
  as a child does; a number that already uses the chatbot is let in at once.
- Each programme numbers its own cases: P-0001 for paediatrics, D-0001 for diabetes.
- Lists show initials and the case number (the child's initials for paediatrics, the patient's
  for diabetes); the full name and MR number are only on the case page, and opening it is
  recorded in the Audit Log.
- Each staff account works in one or more programmes and sees only their cases and alerts.
  Administrators (system_admin) see every programme.
- Staff are alerted for a diabetes check that reaches Tier 3 (emergency, red) or Tier 2-URGENT
  (review within 48 hours, yellow). This is our proposal, to be confirmed by the diabetes
  clinicians: the diabetes chatbot itself raises no alerts.
- The IMNCI tools (the chart, guideline help, medicine reminders, check-ins, the study) stay
  paediatric.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from shalamar import access as acc
from shalamar import admin

PAEDIATRICS, DIABETES = "paediatrics", "diabetes"
PROGRAMMES = (PAEDIATRICS, DIABETES)
NAMES = {PAEDIATRICS: "Child's illness", DIABETES: "Diabetes"}
PREFIX = {PAEDIATRICS: "P", DIABETES: "D"}
# The diabetes chatbot's tiers (bots/diabetes/src/triage_bot/rules/tiers.py) as the case list's
# colours: the dot and "most urgent first". The words staff read are the tier's own label.
TIER_COLOUR = {4: "pink", 3: "yellow", 2: "green", 1: "green"}
# The consent for a number registered for diabetes only: the paediatric wording speaks of "your
# child". The same buttons ("I agree" / "I don't agree"); new words, not yet agreed with Shalamar
# in Urdu, so sent in English (knowledge/urdu.yaml).
CONSENT_DIABETES = {
    "text": "Shalamar is testing this chatbot in a research study. Your answers are saved so Shalamar "
    "doctors can see them, and are used for the study without your name. Taking part is your choice, "
    "and your care will not change if you say no. Do you agree?",
    "thanks": "This chatbot only tells you how urgently you should be seen. It does not diagnose or "
    "replace a doctor, and Shalamar Hospital is not responsible for decisions made on its advice alone.",
    "declined": "No problem, the chatbot will not ask any questions. If you are unwell, call Shalamar on "
    "042-111-205-205 or come to Shalamar emergency. If you change your mind, send any message.",
}
TIER_SHORT = {4: "Tier 3: emergency", 3: "Tier 2-URGENT: within 48 h", 2: "Tier 2: routine review", 1: "Tier 1: home"}


# ---- who sees what -------------------------------------------------------------------------


def parse(text: str | None) -> list[str]:
    """A stored list ("diabetes,paediatrics") as the programmes it names, in the usual order."""
    named = {p.strip() for p in (text or "").split(",")}
    return [p for p in PROGRAMMES if p in named]


def of_staff(user: dict) -> set[str]:
    """The programmes a staff member sees: every one for an administrator."""
    if "system_admin" in (user.get("roles") or []):
        return set(PROGRAMMES)
    return set(user.get("programmes") or [PAEDIATRICS])


def initials(name: str | None) -> str:
    """ "Zainab Ali" -> "Z.A.", "Sara" -> "S.": what lists show instead of a name."""
    words = [w for w in (name or "").replace(".", " ").split() if w[:1].isalpha()]
    return "".join(f"{w[0].upper()}." for w in words[:3]) or "?"


def case_number(programme: str, n: int) -> str:
    return f"{PREFIX[programme]}-{n:04d}"


# ---- diabetes patients at the desk ---------------------------------------------------------


def diabetes_patient(store: Any, phone: str) -> dict | None:
    found = store.patients_for(phone, DIABETES)
    return found[-1] if found else None


def register_patient(store: Any, by: dict, phone: str, name: str, mr: str, programme: str = DIABETES) -> dict:
    """A diabetes patient registered at the desk, on the number they will write from. A number
    new to the chatbot gets a one-time code for the patient (shown once); a number that already
    uses it is let in at once."""
    from shalamar.store import normalise_phone

    if programme != DIABETES:
        return {"error": "Patients are registered here for diabetes only; children on the family form."}
    digits = normalise_phone((phone or "").strip())
    name, mr = (name or "").strip(), (mr or "").strip()
    if len(digits) < 10:
        return {"error": "Enter the patient's mobile number in full, for example 0300 1234567."}
    if not name:
        return {"error": "Enter the patient's name."}
    if not mr:
        return {"error": "Enter the patient's MR number."}
    if (other := store.patient_with_mr(DIABETES, mr)) is not None:
        where = "this number" if other["phone"] == digits else f"the number ending {other['phone'][-4:]}"
        return {"error": f"MR {mr} is already registered for diabetes, with {where}."}
    if diabetes_patient(store, digits) is not None:
        return {"error": "This number already has a diabetes patient. One patient per number."}
    record = store.enrolment(digits)
    if record is None:
        store.enrol(digits, mr, "", acc.otp_expiry(), by=by["name"])
        store.link_phone(digits, store.household_for("phone", digits), "")
        store.set_programmes(digits, {DIABETES})
    else:
        store.set_programmes(digits, store.programmes(digits) | {DIABETES})
    active = acc.state_of(store.enrolment(digits)) == acc.ACTIVE
    patient = store.add_patient(digits, DIABETES, name, mr, by=by["name"], verified=active)
    code = None if active else issue_code(store, patient, by["name"])
    store.audit("registered_patient", sender_id=digits, detail=f"diabetes, MR {mr}, by {by['username']}")
    return {
        "ok": True,
        "phone": digits,
        "code": code or "",
        "codes": [
            {"phone": digits, "relation": "", "child": name, "child_id": patient["id"], "code": code, "qr_url": ""}
        ]
        if code
        else [],
        "code_hours": acc.OTP_VALID_HOURS,
        "warnings": [] if code else ["This number already uses the chatbot: no code is needed."],
    }


def issue_code(store: Any, patient: dict, by: str) -> str:
    code = acc.new_code()
    store.update_patient(
        patient["id"],
        otp_hash=acc.hash_child_code(patient["phone"], patient["id"], code),
        otp_expires_at=acc.otp_expiry(),
        verified_at=None,
    )
    store.audit("code_reissued", sender_id=patient["phone"], detail=f"diabetes patient, by {by}")
    return code


def new_patient_code(store: Any, by: dict, phone: str) -> dict:
    """A fresh 24-hour code for the number's diabetes patient."""
    patient = diabetes_patient(store, phone)
    if patient is None:
        return {"error": "This number has no diabetes patient."}
    code = issue_code(store, patient, by["name"])
    return {
        "ok": True,
        "phone": patient["phone"],
        "code": code,
        "codes": [
            {
                "phone": patient["phone"],
                "relation": "",
                "child": patient["name"],
                "child_id": patient["id"],
                "code": code,
                "qr_url": "",
            }
        ],
        "code_hours": acc.OTP_VALID_HOURS,
        "warnings": [],
    }


def match_code(store: Any, phone: str, code: str) -> dict | None:
    """The number's diabetes patient whose waiting code this is, or None."""
    for p in store.patients_for(phone):
        if not p.get("verified_at") and acc.child_code_matches(p, phone, p["id"], code):
            return p
    return None


def accept_code(store: Any, phone: str, patient: dict, channel: str) -> None:
    store.update_patient(patient["id"], verified_at=acc._now().isoformat(timespec="seconds"), otp_hash=None)
    record = store.enrolment(phone)
    if acc.state_of(record) == acc.AWAITING_OTP:
        store.grant_access(phone)
        store.audit("access_granted", channel=channel, sender_id=phone, detail=(record or {}).get("mr_number", ""))
    store.audit("patient_code_accepted", channel=channel, sender_id=phone, detail=patient["programme"])


def patient_rows(store: Any, phone: str) -> list[dict]:
    """The Patient Registry's view of a number's diabetes patients."""
    out = []
    for p in store.patients_for(phone):
        until = acc._parse(p.get("otp_expires_at"))
        state = "active" if p.get("verified_at") else ("waiting" if until and until > acc._now() else "expired")
        out.append(
            {
                "id": p["id"],
                "programme": p["programme"],
                "name": p["name"],
                "mr": p["mr"],
                "code_state": state,
                "code_state_text": {"active": "Active", "waiting": "Waiting for code", "expired": "Code expired"}[
                    state
                ],
            }
        )
    return out


def set_programmes(store: Any, by: dict, phone: str, chosen: list[str]) -> dict:
    """The programmes a registered number may use (the Patient Registry)."""
    want = set(parse(",".join(chosen)))
    if not store.enrolment(phone):
        return {"error": "This number is not registered."}
    if not want:
        return {"error": "Choose at least one programme."}
    if DIABETES in want and diabetes_patient(store, phone) is None:
        return {"error": "Register the diabetes patient first (name and MR number)."}
    store.set_programmes(phone, want)
    store.audit("programmes_changed", sender_id=phone, detail=f"{', '.join(sorted(want))} by {by['username']}")
    return {"ok": True}


# ---- the case list ---------------------------------------------------------------------------


def records(store: Any):
    """The diabetes chatbot's records, beside the platform's own database (as whatsapp.py keeps
    them); None if its package is not installed."""
    try:
        from diabetes_bot import DiabetesRecords
    except ImportError:  # pragma: no cover - the workspace always installs it
        return None
    return DiabetesRecords(Path(store.path).parent)


def _numbers(store: Any, programme: str, refs: list[str]) -> dict[str, str]:
    return {ref: case_number(programme, n) for ref, n in store.case_numbers(programme, refs).items()}


def diabetes_number(store: Any, ref: str) -> str:
    """One diabetes check's case number. Every check is numbered first, oldest first, so numbers
    follow the order the checks started whichever is asked for first (an alert, a case page)."""
    found = records(store)
    refs = [c["ref"] for c in found.checks()] if found else []
    return _numbers(store, DIABETES, [*refs, ref] if ref not in refs else refs)[ref]


def case_list(store: Any, engine: Any, user: dict) -> list[dict]:
    """Every case of the programmes this staff member works in, newest first: initials and a
    case number, never a name or MR number."""
    seen = of_staff(user)
    rows: list[dict] = []
    if PAEDIATRICS in seen:
        order = [r[0] for r in store.db.execute("SELECT id FROM assessment ORDER BY started_at, id")]
        numbers = _numbers(store, PAEDIATRICS, order)
        for r in admin.conversations(store, engine=engine):
            rows.append(
                {
                    **r,
                    "programme": PAEDIATRICS,
                    "case_number": numbers.get(r["id"], ""),
                    "child": initials(r["child"]),
                    "mr": None,
                    "outcome_label": None,
                    "needs_review": False,
                }
            )
    if DIABETES in seen:
        rows.extend(diabetes_rows(store))
    return sorted(rows, key=lambda r: r["started_at"] or "", reverse=True)


def diabetes_rows(store: Any) -> list[dict]:
    found = records(store)
    checks = found.checks() if found else []
    numbers = _numbers(store, DIABETES, [c["ref"] for c in checks])
    out = []
    for c in checks:
        patient = diabetes_patient(store, c["patient"])
        tier = c["tier"]
        done = c["state"] == "complete"
        out.append(
            {
                "id": c["ref"],
                "programme": DIABETES,
                "case_number": numbers[c["ref"]],
                "family": "d" + hashlib.sha256(c["patient"].encode()).hexdigest()[:16],
                "who": admin._who("whatsapp", c["patient"]),
                "relation": "",
                "child": initials(patient["name"] if patient else None),
                "child_id": patient["id"] if patient else "",
                "child_months": None,
                "on_record": patient is not None,
                "mr": None,
                "state": c["state"],
                "colour": TIER_COLOUR.get(tier) if done and tier else None,
                "outcome_label": TIER_SHORT.get(tier) if done and tier else ("No matching rule" if done else None),
                "needs_review": c["needs_review"],
                "rules_version": None,
                "differs_today": None,
                "not_covered": done and not tier,
                "escalated": False,
                "whatsapp": True,
                "started_at": c["started_at"],
                "last_at": c["last_at"],
                "completed_at": c["last_at"] if done else None,
                "stopped_at": None,
                "since_stop": 0,
                "cannot_go_at": None,
                "answers": c["turns"],
                "assignment": None,
                "checkin": None,
                "doctor": None,
            }
        )
    return out


def diabetes_case(store: Any, ref: str) -> dict | None:
    """One diabetes check for its case page: the patient's full name and MR number, the
    conversation, the tier and the rule that decided it."""
    found = records(store)
    check = found.check(ref) if found else None
    if check is None:
        return None
    patient = diabetes_patient(store, check["patient"])
    return {
        "id": ref,
        "case_number": diabetes_number(store, ref),
        "patient": {
            "name": patient["name"] if patient else "Not registered",
            "mr": patient["mr"] if patient else None,
            "who": admin._who("whatsapp", check["patient"]),
        },
        "state": check["state"],
        "tier": check["tier"],
        "tier_label": check["tier_label"],
        "outcome_label": TIER_SHORT.get(check["tier"]) if check["tier"] else None,
        "rule_id": check["rule_id"],
        "reason_code": check["reason_code"],
        "needs_review": check["needs_review"],
        "started_at": check["started_at"],
        "last_at": check["last_at"],
        "decisions": check["decisions"],
        "chat": check["messages"],
    }


def _patient_phone(store: Any, ref: str) -> tuple[str, str]:
    found = records(store)
    check = found.check(ref) if found else None
    if check is None:
        return "", ""
    patient = diabetes_patient(store, check["patient"])
    return check["patient"], patient["id"] if patient else ""


def record_view(store: Any, user: dict, ref: str) -> None:
    """Opening a diabetes case shows the patient's full name: recorded, once per person per case
    every half hour, as for a paediatric case."""
    phone, patient_id = _patient_phone(store, ref)
    store.audit_viewed(
        user["username"], ref, channel="whatsapp", sender_id=phone, child_id=patient_id, action="diabetes_case_viewed"
    )


# ---- alerts ------------------------------------------------------------------------------------


def diabetes_alert(store: Any, check: dict | None) -> None:
    """A staff alert when a diabetes check reaches Tier 3 (red) or Tier 2-URGENT (yellow): once per
    check and tier, so an outcome that moves up raises it again."""
    if not check or check.get("state") != "complete" or check.get("tier") not in (4, 3):
        return
    patient = diabetes_patient(store, check["patient"])
    emergency = check["tier"] == 4
    number = diabetes_number(store, check["ref"])
    store.add_alert(
        "diabetes_emergency" if emergency else "diabetes_urgent",
        "Diabetes emergency: Tier 3, told to call 1122 or go to emergency now"
        if emergency
        else "Diabetes: urgent review within 48 hours (Tier 2-URGENT)",
        level="bad" if emergency else "warn",
        detail=f"{number} · {initials(patient['name'] if patient else None)} · "
        f"{admin._who('whatsapp', check['patient'])}",
        sender_id=check["patient"],
        key=f"diabetes:{check['ref']}:{check['tier']}",
        programme=DIABETES,
    )
