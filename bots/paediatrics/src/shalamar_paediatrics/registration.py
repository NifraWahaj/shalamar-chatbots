"""
Registering families, for the Patient Registry page.

A family is a phone number with a family MR number and the children
Shalamar has on record. Registering issues a one-time code for each child
(bots/paediatrics/src/shalamar_paediatrics/child_codes.py) to send on WhatsApp; each is shown once and
stored only as a hash. When
Shalamar's records system becomes reachable, `children` can be filled from
it instead of typed in - the page and the conversation stay the same.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from shalamar import access as acc
from shalamar import clock
from shalamar.numbers import count as _count
from shalamar.store import normalise_phone
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.description import PROGRAMME as PAEDIATRIC

_STATE_TEXT = {
    acc.AWAITING_OTP: "Waiting for code",
    acc.ACTIVE: "Active",
    acc.DISABLED: "Switched off",
    acc.UNKNOWN: "Not registered",
}


def _child_problems(children: list[dict]) -> tuple[list[dict], list[str]]:
    """Clean the children typed in, and say what is wrong with any."""
    clean, problems = [], []
    for i, c in enumerate(children or [], 1):
        name = (c.get("name") or "").strip()
        dob_text = (c.get("dob") or "").strip()
        mr = (c.get("mr") or "").strip() or None
        if not name and not dob_text:
            continue
        if not name:
            problems.append(f"Child {i}: enter a name.")
            continue
        try:
            dob = date.fromisoformat(dob_text)
        except ValueError:
            problems.append(f"{name}: enter the date of birth.")
            continue
        if dob > clock.today():
            problems.append(f"{name}: the date of birth is in the future.")
            continue
        clean.append({"name": name, "dob": dob.isoformat(), "mr": mr, "months": (clock.today() - dob).days / 30.4375})
    return clean, problems


RELATIONS = ("Mother", "Father", "Guardian")
# One parent and one number per family.
MAX_NUMBERS = 1


def _number_row(store, phone: str) -> dict:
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


def _mr_taken(store, children: list[dict], home: str | None = None, except_child: str | None = None) -> str | None:
    """A child MR number already on record in another family (or for another child):
    the message to show, pointing to that family. MR numbers are optional until the EMR
    is connected, so only the ones given are checked."""
    for c in children:
        if not c.get("mr"):
            continue
        row = store.db.execute(
            "SELECT id, label, household_id, emr_id FROM child WHERE lower(emr_id)=lower(?)", (c["mr"],)
        ).fetchone()
        if row is None:
            # One of a child's further MR numbers (bots/paediatrics/src/shalamar_paediatrics/child_codes.py).
            row = store.db.execute(
                """SELECT c.id, c.label, c.household_id, m.mr AS emr_id
                   FROM child_mr m JOIN child c ON c.id = m.child_id WHERE lower(m.mr)=lower(?)""",
                (c["mr"],),
            ).fetchone()
        if row is None or row["id"] == except_child:
            continue
        if home is not None and row["household_id"] == home and except_child is None:
            return f"{row['label']} ({row['emr_id']}) is already registered in this family."
        nums = store.family_phones(row["household_id"])
        shown = (
            ", ".join(
                f"0{p['phone'][2:5]} ...{p['phone'][-4:]}" + (f" ({p['relation']})" if p["relation"] else "")
                for p in nums
            )
            or "another number"
        )
        return (
            f"{row['label']} ({row['emr_id']}) is already registered, with {shown}. "
            f"Find that family in the list and use Add child there."
        )
    return None


# ---- possible duplicates: the same child entered twice without an MR number ----------------
# Until the EMR is linked there is no identifier every child has. A child with the same date of
# birth and a similar name is probably the same child (the father registered separately from
# the mother). It can't be certain - two children can share both - so staff are warned and
# decide; going ahead anyway is recorded in the audit log.

_TITLES = {"muhammad", "mohammad", "muhammed", "mohammed", "mohd", "md", "m", "syed", "baby", "bibi", "sheikh"}


def _skeleton(word: str) -> str:
    """First letter plus the consonants, ignoring h, w and y: Ayesha, Aisha and Aysha
    all become "as"; Fatima and Fatma both become "ftm"."""
    w = "".join(ch for ch in word.lower() if ch.isalpha())
    return (w[:1] + "".join(ch for ch in w[1:] if ch not in "aeiouhwy")) if w else ""


def similar_names(a: str, b: str) -> bool:
    from difflib import SequenceMatcher

    ta = list("".join(ch if ch.isalpha() else " " for ch in a.lower()).split())
    tb = list("".join(ch if ch.isalpha() else " " for ch in b.lower()).split())
    if not ta or not tb:
        return False
    if "".join(ta) == "".join(tb) or SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() >= 0.8:
        return True
    if _skeleton("".join(ta)) == _skeleton("".join(tb)):
        return True
    # a shared given name, ignoring titles: "Muhammad Ali" and "M. Ali"
    ka = {_skeleton(t) for t in ta if t not in _TITLES and len(t) >= 3}
    kb = {_skeleton(t) for t in tb if t not in _TITLES and len(t) >= 3}
    return bool(ka & kb)


def possible_duplicates(store, children: list[dict], except_child: str | None = None) -> list[dict]:
    """Children already on record with the same date of birth and a similar name."""
    out = []
    for c in children:
        for row in store.db.execute(
            "SELECT id, label, dob, household_id FROM child WHERE dob=? AND source='registered'", (c["dob"],)
        ).fetchall():
            if row["id"] == except_child or not similar_names(c["name"], row["label"]):
                continue
            nums = store.family_phones(row["household_id"])
            out.append(
                {
                    "id": row["id"],
                    "name": row["label"],
                    "dob": row["dob"],
                    "entered": c["name"],
                    "family": nums[0]["phone"] if nums else "",
                    "numbers": [
                        f"0{p['phone'][2:5]} ...{p['phone'][-4:]}" + (f" ({p['relation']})" if p["relation"] else "")
                        for p in nums
                    ],
                }
            )
    return out


def _duplicate_reply(dups: list[dict]) -> dict:
    d = dups[0]
    dob = date.fromisoformat(d["dob"]) if d["dob"] else None
    born = f"{dob.day} {dob:%b %Y}" if dob else ""
    return {
        "error": f"Possibly already registered: {d['name']}, born {born}, with "
        f"{', '.join(d['numbers']) or 'another number'}. If this is the same child, use Add child "
        f"on that family instead.",
        "duplicate": dups,
        "needs_confirm": True,
    }


def _family(store, e: dict) -> dict:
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
                "months": round(k.age_months()) if k.age_months() is not None else None,
                "on_record": k.source == "registered",
                **child_codes.row(store, k),
            }
            for k in kids
        ],
    }


def family(store, phone: str) -> dict:
    """The family on this number, or why there is none to show."""
    e = store.enrolment(phone)
    if e is None or PAEDIATRIC not in store.programmes(phone):
        return {"error": "This number is not registered."}
    return _family(store, e)


def _clean_numbers(store, numbers: list[dict]) -> tuple[list[dict], str | None]:
    clean: list[dict] = []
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


def register(
    store,
    by: dict,
    phone: str,
    mr: str,
    children: list[dict],
    numbers: list[dict] | None = None,
    confirm_duplicate: bool = False,
) -> dict:
    """Register a family: the parent's number (with who they are), the family MR number
    and the children. The number gets a one-time code."""
    numbers, problem = _clean_numbers(store, numbers if numbers else [{"phone": phone}])
    if problem:
        return {"error": problem}
    clean, problems = _child_problems(children)
    if problems:
        return {"error": " ".join(problems)}
    if not clean:
        return {"error": "Add at least one child."}
    if len({c["mr"].lower() for c in clean if c["mr"]}) < len([c for c in clean if c["mr"]]):
        return {"error": "The same MR number is entered for two children."}
    taken = _mr_taken(store, clean)
    if taken:
        return {"error": taken}
    dups = possible_duplicates(store, clean)
    if dups and not confirm_duplicate:
        return _duplicate_reply(dups)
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
        code = child_codes.issue(store, first, kid.id, by["name"])
        codes.append(
            {
                "phone": first,
                "relation": numbers[0]["relation"],
                "child": kid.label,
                "child_id": kid.id,
                "code": code,
                "qr_url": child_codes.qr_url(code),
            }
        )
    if dups:
        # The child already on record by its id: the Audit Log keeps IDs only (audit_log.py).
        store.audit(
            "duplicate_overridden",
            sender_id=first,
            detail=f"{{words}} by {by['username']}",
            words=", ".join(f"{d['entered']} / born:{d['id']}" for d in dups),
        )
    store.audit(
        "enrolled",
        sender_id=first,
        detail=f"{_count(len(clean), 'child', 'children')} {{words}}, {_count(len(numbers), 'number')} by {by['username']}",
        words=f"({', '.join(c['name'] for c in clean)})",
    )
    return {
        "ok": True,
        "phone": first,
        "code": codes[0]["code"],
        "codes": codes,
        "code_hours": acc.OTP_VALID_HOURS,
        "warnings": [
            f"{c['name']} is outside 2 to 59 months, so will be directed to Shalamar rather than assessed."
            for c in clean
            if not 2 <= c["months"] < 60
        ],
    }


def keep_child(store, by: dict, phone: str, child: dict, confirm_duplicate: bool = False) -> dict:
    """Check and record one child on this number, without a code: `{"child", "months"}`, or what is
    wrong. The number need not be registered yet."""
    phone = normalise_phone(phone)
    clean, problems = _child_problems([child])
    if problems or not clean:
        return {"error": " ".join(problems) or "Enter the child's name and date of birth."}
    c = clean[0]
    taken = _mr_taken(store, [c], home=store.family_of("phone", phone) or None)
    if taken:
        return {"error": taken}
    dups = possible_duplicates(store, [c])
    if dups and not confirm_duplicate:
        return _duplicate_reply(dups)
    home = store.household_for("phone", phone)
    if dups:
        store.audit(
            "duplicate_overridden",
            sender_id=phone,
            detail=f"{{words}} by {by['username']}",
            words=f"{c['name']} / born:{dups[0]['id']}",
        )
    kid = store.register_child(home, c["name"], dob=c["dob"], emr_id=c["mr"])
    store.audit("registered_child", sender_id=phone, child_id=kid.id, detail=f"by {by['username']}")
    return {"child": kid, "months": c["months"]}


def _outside(name: str, months: float) -> list[str]:
    if 2 <= months < 60:
        return []
    return [f"{name} is outside 2 to 59 months, so will be directed to Shalamar rather than assessed."]


def add_child(store, by: dict, phone: str, child: dict, confirm_duplicate: bool = False) -> dict:
    e = store.enrolment(phone)
    if e is None:
        return {"error": "This number is not registered."}
    kept = keep_child(store, by, e["phone"], child, confirm_duplicate)
    if "error" in kept:
        return kept
    kid = kept["child"]
    code = child_codes.issue(store, e["phone"], kid.id, by["name"])
    out: dict[str, Any] = {
        "ok": True,
        "phone": e["phone"],
        "code": code,
        "code_hours": acc.OTP_VALID_HOURS,
        "codes": [
            {
                "phone": e["phone"],
                "relation": store.relation_of(e["phone"]),
                "child": kid.label,
                "child_id": kid.id,
                "code": code,
                "qr_url": child_codes.qr_url(code),
            }
        ],
    }
    if warnings := _outside(kid.label, kept["months"]):
        out["warnings"] = warnings
    return out


# ---- the shared registry's hooks (src/shalamar/registering.py) --------------------------------


def _values(kid) -> dict[str, str]:
    return {"name": kid.label, "dob": kid.dob or "", "mr": kid.emr_id or ""}


def subjects(store, phone: str) -> list[dict]:
    """The children on this number, as the platform's registry shows anyone registered."""
    home = store.family_of("phone", phone)
    return [{"id": k.id, "values": _values(k)} for k in store.children(home)] if home else []


def find_subjects(store, words: str) -> list[str]:
    """The numbers of families with a child whose name or MR number has these words."""
    homes = store.db.execute(
        """SELECT DISTINCT c.household_id FROM child c LEFT JOIN child_mr m ON m.child_id = c.id
            WHERE instr(lower(c.label), lower(:w)) OR instr(lower(coalesce(c.emr_id, '')), lower(:w))
               OR instr(lower(coalesce(m.mr, '')), lower(:w))""",
        {"w": words},
    ).fetchall()
    return [p["phone"] for home in homes for p in store.family_phones(home[0])]


def register_subject(store, by: dict, phone: str, values: dict, confirmed: bool) -> dict:
    kept = keep_child(store, by, phone, values, confirmed)
    if "error" in kept:
        return kept
    return {"id": kept["child"].id, "warnings": _outside(kept["child"].label, kept["months"])}


def edit_subject(store, by: dict, child_id: str, values: dict, confirmed: bool) -> dict:
    row = store.db.execute("SELECT household_id FROM child WHERE id=?", (child_id,)).fetchone()
    phones = store.family_phones(row["household_id"]) if row else []
    if not phones:
        return {"error": "That child is not registered."}
    return edit_child(store, by, phones[0]["phone"], child_id, values, confirmed)


def edit_child(store, by: dict, phone: str, child_id: str, child: dict, confirm_duplicate: bool = False) -> dict:
    """Correct a child's name, date of birth or MR number."""
    e = store.enrolment(phone)
    if e is None:
        return {"error": "This number is not registered."}
    home = store.household_for("phone", e["phone"])
    kid = next((k for k in store.children(home) if k.id == child_id), None)
    if kid is None:
        return {"error": "That child is not in this family."}
    clean, problems = _child_problems([child])
    if problems or not clean:
        return {"error": " ".join(problems) or "Enter the child's name and date of birth."}
    c = clean[0]
    taken = _mr_taken(store, [c], except_child=kid.id)
    if taken:
        return {"error": taken}
    dups = possible_duplicates(store, [c], except_child=kid.id)
    if dups and not confirm_duplicate:
        return _duplicate_reply(dups)
    if dups:
        store.audit(
            "duplicate_overridden",
            sender_id=e["phone"],
            detail=f"{{words}} by {by['username']}",
            words=f"{c['name']} / born:{dups[0]['id']}",
        )
    store.edit_child(kid.id, c["name"], c["dob"], c["mr"])
    # Before and after, field by field, so a correction can always be traced.
    changes = [
        f"{label} {old or '(none)'} to {new or '(none)'}"
        for label, old, new in (
            ("name", kid.label, c["name"]),
            ("date of birth", kid.dob, c["dob"]),
            ("MR", kid.emr_id, c["mr"]),
        )
        if (old or "") != (new or "")
    ]
    store.audit(
        "child_edited",
        sender_id=e["phone"],
        child_id=kid.id,
        detail=f"{{words}} by {by['username']}",
        words=f"{kid.label}: {'; '.join(changes) or 'no change'}",
    )
    return {"ok": True}


# ---- one child: a new code, further MR numbers, the same child as another (child_codes.py) ----


def _family_child(store, phone: str, child_id: str) -> tuple[dict | None, Any, str | None]:
    """The family's enrolment and the child, or the message to show."""
    e = store.enrolment(phone)
    if e is None:
        return None, None, "This number is not registered."
    home = store.household_for("phone", e["phone"])
    kid = next((k for k in store.children(home) if k.id == child_id), None)
    if kid is None:
        return e, None, "That child is not in this family."
    return e, kid, None


def new_child_code(store, by: dict, phone: str, child_id: str) -> dict:
    """A fresh 24-hour code for one child: lost, not used in time, or a new phone."""
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    code = child_codes.issue(store, e["phone"], kid.id, by["name"])
    store.audit("child_code_issued", sender_id=e["phone"], child_id=kid.id, detail=f"by {by['username']}")
    return {
        "ok": True,
        "phone": e["phone"],
        "code": code,
        "code_hours": acc.OTP_VALID_HOURS,
        "codes": [
            {
                "phone": e["phone"],
                "relation": store.relation_of(e["phone"]),
                "child": kid.label,
                "child_id": kid.id,
                "code": code,
                "qr_url": child_codes.qr_url(code),
            }
        ],
    }


def add_child_mr(store, by: dict, phone: str, child_id: str, mr: str) -> dict:
    """A further MR number for a child, when Shalamar's system gave them another."""
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    mr = (mr or "").strip()
    if not mr:
        return {"error": "Enter the MR number."}
    owner = store.child_with_mr(mr)
    if owner == kid.id:
        return {"error": f"{mr} is already on {kid.label}'s record."}
    if owner is not None:
        other = store.get_child(owner)
        return {
            "error": f"{mr} is already on {other.label if other else 'another child'}'s record. "
            "If they are the same child, use Same child as instead."
        }
    store.add_child_mr(kid.id, mr, by=by["name"])
    store.audit(
        "child_mr_added",
        sender_id=e["phone"],
        child_id=kid.id,
        detail=f"{{words}} by {by['username']}",
        words=f"{kid.label}: {mr}",
    )
    return {"ok": True}


def remove_child_mr(store, by: dict, phone: str, child_id: str, mr: str) -> dict:
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    if not store.remove_child_mr(kid.id, (mr or "").strip()):
        return {"error": "That MR number is not one of this child's further MR numbers."}
    store.audit(
        "child_mr_removed",
        sender_id=e["phone"],
        child_id=kid.id,
        detail=f"{{words}} by {by['username']}",
        words=f"{kid.label}: {mr}",
    )
    return {"ok": True}


def link_child(store, by: dict, phone: str, child_id: str, same_as: str) -> dict:
    """Record that this child is the same child as another record, found by its MR number (or
    its id). Only a link: both records, and everything on them, stay as they are."""
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    same_as = (same_as or "").strip()
    other = store.get_child(same_as) if same_as else None
    if other is None and same_as:
        found = store.child_with_mr(same_as)
        other = store.get_child(found) if found else None
    if other is None or other.source != "registered":
        return {"error": "No registered child has that MR number. Enter the MR number of the other record."}
    if other.id == kid.id:
        return {"error": "Choose a different record."}
    store.link_child(kid.id, other.id, by=by["name"])
    store.audit(
        "child_linked",
        sender_id=e["phone"],
        child_id=kid.id,
        detail=f"child:{kid.id} same child as child:{other.id} (childmr:{other.id}) by {by['username']}",
    )
    return {"ok": True}


def unlink_child(store, by: dict, phone: str, child_id: str) -> dict:
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    if not store.unlink_child(kid.id):
        return {"error": "This child is not linked to another record."}
    store.audit("child_unlinked", sender_id=e["phone"], child_id=kid.id, detail=f"by {by['username']}")
    return {"ok": True}
