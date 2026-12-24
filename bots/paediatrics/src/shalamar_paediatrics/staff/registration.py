"""
Registering families, for the Patient Registry page.

A family is a phone number with a family MR number and the children
Shalamar has on record. Registering issues a one-time code for each child
(bots/paediatrics/src/shalamar_paediatrics/child_codes.py) to send on WhatsApp; each is shown once and
stored only as a hash. What staff do to one child's record afterwards is in child_records.py. When
Shalamar's records system becomes reachable, `children` can be filled from
it instead of typed in - the page and the conversation stay the same.
"""

from __future__ import annotations

from typing import Any

from shalamar import access as acc
from shalamar.numbers import count as _count
from shalamar.store import normalise_phone
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.description import PROGRAMME as PAEDIATRIC
from shalamar_paediatrics.staff.child_records import child_problems, code_issued, codes_reply, edit_child
from shalamar_paediatrics.staff.duplicates import duplicate_reply, keep_override, mr_taken, possible_duplicates
from shalamar_paediatrics.store import Child, PaediatricStore

_STATE_TEXT = {
    acc.AWAITING_OTP: "Waiting for code",
    acc.ACTIVE: "Active",
    acc.DISABLED: "Switched off",
    acc.UNKNOWN: "Not registered",
}


RELATIONS = ("Mother", "Father", "Guardian")


# One parent and one number per family.
MAX_NUMBERS = 1


def _number_row(store: PaediatricStore, phone: str) -> dict[str, Any]:
    e = store.enrolment(phone) or {}
    state = acc.state_of(e) if e else acc.UNKNOWN
    # A code that was issued but not sent in time: staff need to give a new one.
    otp_until = acc._parse(e.get("otp_expires_at")) if e else None
    code_expired = state == acc.AWAITING_OTP and (otp_until is None or otp_until <= acc._now())
    return {
        "phone": phone,
        "relation": store.relation_of(phone),
        "state": state,
        "state_text": _STATE_TEXT.get(state, state),
        "code_expired": code_expired,
        "consent": store.consent(e["phone"], PAEDIATRIC),
    }


def _family(store: PaediatricStore, e: dict[str, Any]) -> dict[str, Any]:
    """A family: each of its numbers and its children, youngest first (the most at risk); unknown
    birth dates last."""
    home = store.household_for("phone", e["phone"])
    phones = [p["phone"] for p in store.family_phones(home)] or [e["phone"]]
    numbers = [_number_row(store, p) for p in phones]
    first = numbers[0]
    kids = sorted(store.children(home), key=lambda k: k.dob or "", reverse=True)
    return {
        "phone": first["phone"],
        "mr": e["mr_number"],
        "state": first["state"],
        "state_text": first["state_text"],
        "numbers": numbers,
        "language": store.family_language(first["phone"]),
        "registered_by": e.get("enrolled_by", ""),
        "registered_at": e.get("created_at"),
        "children": [
            {
                "id": k.id,
                "name": k.label,
                "dob": k.dob,
                "mr": k.emr_id,
                "months": None if (age := k.age_months()) is None else round(age),
                "on_record": k.source == "registered",
                **child_codes.row(store, k),
            }
            for k in kids
        ],
    }


def family(store: PaediatricStore, phone: str) -> dict[str, Any]:
    """The family on this number, or why there is none to show."""
    e = store.enrolment(phone)
    if e is None or PAEDIATRIC not in store.programmes(phone):
        return {"error": "This number is not registered."}
    return _family(store, e)


def _clean_numbers(store: PaediatricStore, numbers: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    clean: list[dict[str, Any]] = []
    for n in numbers or []:
        digits = normalise_phone((n.get("phone") or "").strip())
        if not digits:
            continue
        if len(digits) < 10:
            return [], "Enter each mobile number in full, for example 0300 1234567."
        if any(c["phone"] == digits for c in clean):
            return [], "The same number is entered twice."
        if store.enrolment(digits):
            return [], f"{digits[-4:]}: this number is already registered. Find it in the list."
        rel = (n.get("relation") or "").strip().title()
        rel = rel if rel in RELATIONS else ""
        clean.append({"phone": digits, "relation": rel})
    if not clean:
        return [], "Enter the family's mobile number, for example 0300 1234567."
    if len(clean) > MAX_NUMBERS:
        return [], "A family has one number: the parent who uses the chatbot."
    return clean, None


def _clean_children(store: PaediatricStore, children: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    """The family's children as typed in, or what is wrong with them."""
    clean, problems = child_problems(children)
    if problems:
        return [], " ".join(problems)
    if not clean:
        return [], "Add at least one child."
    given = [c["mr"] for c in clean if c["mr"]]
    if len({mr.lower() for mr in given}) < len(given):
        return [], "The same MR number is entered for two children."
    return clean, mr_taken(store, clean)


def register(
    store: PaediatricStore,
    by: dict[str, Any],
    phone: str,
    mr: str,
    children: list[dict[str, Any]],
    numbers: list[dict[str, Any]] | None = None,
    confirm_duplicate: bool = False,
) -> dict[str, Any]:
    """Register a family: the parent's number (with who they are), the family MR number
    and the children. The number gets a one-time code."""
    numbers, problem = _clean_numbers(store, numbers if numbers else [{"phone": phone}])
    if problem:
        return {"error": problem}
    clean, problem = _clean_children(store, children)
    if problem:
        return {"error": problem}
    dups = possible_duplicates(store, clean)
    if dups and not confirm_duplicate:
        return duplicate_reply(dups)
    # There is no family MR number: MR numbers belong to the children. The registration
    # keeps the first child's MR, if any, for the record.
    mr = (mr or "").strip() or next((c["mr"] for c in clean if c["mr"]), "")
    first = numbers[0]["phone"]
    home = store.household_for("phone", first)
    for n in numbers:
        # No family code: each child has their own (bots/paediatrics/src/shalamar_paediatrics/child_codes.py).
        store.enrol(n["phone"], mr, "", acc.otp_expiry(), by=by["name"], programmes={PAEDIATRIC})
        store.link_phone(n["phone"], home, n["relation"])
    codes = []
    for c in clean:
        kid = store.register_child(home, c["name"], dob=c["dob"], emr_id=c["mr"])
        codes.append(code_issued(store, by, first, kid))
    if dups:
        keep_override(store, by, first, dups)
    store.audit(
        "enrolled",
        sender_id=first,
        detail=f"{_count(len(clean), 'child', 'children')} {{words}}, {_count(len(numbers), 'number')} by {by['username']}",
        words=f"({', '.join(c['name'] for c in clean)})",
    )
    warnings = [line for c in clean for line in _outside(c["name"], c["months"])]
    return {**codes_reply(first, codes), "warnings": warnings}


def keep_child(
    store: PaediatricStore, by: dict[str, Any], phone: str, child: dict[str, Any], confirm_duplicate: bool = False
) -> dict[str, Any]:
    """Check and record one child on this number, without a code: `{"child", "months"}`, or what is
    wrong. The number need not be registered yet."""
    phone = normalise_phone(phone)
    clean, problems = child_problems([child])
    if problems or not clean:
        return {"error": " ".join(problems) or "Enter the child's name and date of birth."}
    c = clean[0]
    taken = mr_taken(store, [c], home=store.family_of("phone", phone) or None)
    if taken:
        return {"error": taken}
    dups = possible_duplicates(store, [c])
    if dups and not confirm_duplicate:
        return duplicate_reply(dups)
    home = store.household_for("phone", phone)
    if dups:
        keep_override(store, by, phone, dups[:1])
    kid = store.register_child(home, c["name"], dob=c["dob"], emr_id=c["mr"])
    store.audit("registered_child", sender_id=phone, child_id=kid.id, detail=f"by {by['username']}")
    return {"child": kid, "months": c["months"]}


def _outside(name: str, months: float) -> list[str]:
    if 2 <= months < 60:
        return []
    return [f"{name} is outside 2 to 59 months, so will be directed to Shalamar rather than assessed."]


def add_child(
    store: PaediatricStore, by: dict[str, Any], phone: str, child: dict[str, Any], confirm_duplicate: bool = False
) -> dict[str, Any]:
    e = store.enrolment(phone)
    if e is None:
        return {"error": "This number is not registered."}
    kept = keep_child(store, by, e["phone"], child, confirm_duplicate)
    if "error" in kept:
        return kept
    kid = kept["child"]
    out = codes_reply(e["phone"], [code_issued(store, by, e["phone"], kid)])
    if warnings := _outside(kid.label, kept["months"]):
        out["warnings"] = warnings
    return out


# ---- the shared registry's hooks (src/shalamar/registering.py) --------------------------------
def _values(kid: Child) -> dict[str, str]:
    return {"name": kid.label, "dob": kid.dob or "", "mr": kid.emr_id or ""}


def subjects(store: PaediatricStore, phone: str) -> list[dict[str, Any]]:
    """The children on this number, as the platform's registry shows anyone registered."""
    home = store.family_of("phone", phone)
    return [{"id": k.id, "values": _values(k)} for k in store.children(home)] if home else []


def find_subjects(store: PaediatricStore, words: str) -> list[str]:
    """The numbers of families with a child whose name or MR number has these words."""
    homes = store.households_with(words)
    return [p["phone"] for home in homes for p in store.family_phones(home)]


def register_subject(
    store: PaediatricStore, by: dict[str, Any], phone: str, values: dict[str, Any], confirmed: bool
) -> dict[str, Any]:
    kept = keep_child(store, by, phone, values, confirmed)
    if "error" in kept:
        return kept
    return {"id": kept["child"].id, "warnings": _outside(kept["child"].label, kept["months"])}


def edit_subject(
    store: PaediatricStore, by: dict[str, Any], child_id: str, values: dict[str, Any], confirmed: bool
) -> dict[str, Any]:
    home = store.household_of(child_id)
    phones = store.family_phones(home) if home else []
    if not phones:
        return {"error": "That child is not registered."}
    return edit_child(store, by, phones[0]["phone"], child_id, values, confirmed)
