"""One child's record, for the Patient Registry page: checking what was typed, correcting it, a new code
(bots/paediatrics/src/shalamar_paediatrics/child_codes.py), further MR numbers, and the same child as another
record."""

from __future__ import annotations

from datetime import date
from typing import Any

from shalamar import access as acc
from shalamar import clock
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.staff.duplicates import duplicate_reply, keep_override, mr_taken, possible_duplicates
from shalamar_paediatrics.store import Child, PaediatricStore

YOUNGEST, OLDEST = 2, 60  # months: IMNCI covers 2 to 59 months, and no one else is registered


def child_problems(children: list[dict[str, Any]], new: bool = True) -> tuple[list[dict[str, Any]], list[str]]:
    """Clean the children typed in, and say what is wrong with any. A new child must be 2 to 59
    months old; a correction to one already registered (`new=False`) may be any age, as children
    grow out of the range."""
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
        months = (clock.today() - dob).days / 30.4375
        if new and not YOUNGEST <= months < OLDEST:
            problems.append(f"{name} is outside 2 to 59 months, so cannot be registered for this chatbot.")
            continue
        clean.append({"name": name, "dob": dob.isoformat(), "mr": mr, "months": months})
    return clean, problems


def _family_child(store: PaediatricStore, phone: str, child_id: str) -> tuple[dict[str, Any] | None, Any, str | None]:
    """The family's enrolment and the child, or the message to show."""
    e = store.enrolment(phone)
    if e is None:
        return None, None, "This number is not registered."
    home = store.household_for("phone", e["phone"])
    kid = next((k for k in store.children(home) if k.id == child_id), None)
    if kid is None:
        return e, None, "That child is not in this family."
    return e, kid, None


def code_issued(store: PaediatricStore, by: dict[str, Any], phone: str, kid: Child) -> dict[str, Any]:
    """A new one-time code for this child, as staff are shown it, once."""
    code = child_codes.issue(store, phone, kid.id, by["name"])
    return {
        "phone": phone,
        "relation": store.relation_of(phone),
        "child": kid.label,
        "child_id": kid.id,
        "code": code,
        "qr_url": child_codes.qr_url(code),
    }


def codes_reply(phone: str, codes: list[dict[str, Any]]) -> dict[str, Any]:
    return {"ok": True, "phone": phone, "code": codes[0]["code"], "code_hours": acc.OTP_VALID_HOURS, "codes": codes}


def edit_child(
    store: PaediatricStore,
    by: dict[str, Any],
    phone: str,
    child_id: str,
    child: dict[str, Any],
    confirm_duplicate: bool = False,
) -> dict[str, Any]:
    """Correct a child's name, date of birth or MR number."""
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    clean, problems = child_problems([child], new=False)
    if problems or not clean:
        return {"error": " ".join(problems) or "Enter the child's name and date of birth."}
    c = clean[0]
    taken = mr_taken(store, [c], except_child=kid.id)
    if taken:
        return {"error": taken}
    dups = possible_duplicates(store, [c], except_child=kid.id)
    if dups and not confirm_duplicate:
        return duplicate_reply(dups)
    if dups:
        keep_override(store, by, e["phone"], dups[:1])
    store.edit_child(kid.id, c["name"], c["dob"], c["mr"])
    store.audit(
        "child_edited",
        sender_id=e["phone"],
        child_id=kid.id,
        detail=f"{{words}} by {by['username']}",
        words=f"{kid.label}: {_changes(kid, c)}",
    )
    return {"ok": True}


def _changes(kid: Child, now: dict[str, Any]) -> str:
    """Before and after, field by field, so a correction can always be traced."""
    fields = (("name", kid.label, now["name"]), ("date of birth", kid.dob, now["dob"]), ("MR", kid.emr_id, now["mr"]))
    changes = [
        f"{label} {old or '(none)'} to {new or '(none)'}" for label, old, new in fields if (old or "") != (new or "")
    ]
    return "; ".join(changes) or "no change"


def new_child_code(store: PaediatricStore, by: dict[str, Any], phone: str, child_id: str) -> dict[str, Any]:
    """A fresh 24-hour code for one child: lost, not used in time, or a new phone."""
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    codes = [code_issued(store, by, e["phone"], kid)]
    store.audit("child_code_issued", sender_id=e["phone"], child_id=kid.id, detail=f"by {by['username']}")
    return codes_reply(e["phone"], codes)


def add_child_mr(store: PaediatricStore, by: dict[str, Any], phone: str, child_id: str, mr: str) -> dict[str, Any]:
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


def remove_child_mr(store: PaediatricStore, by: dict[str, Any], phone: str, child_id: str, mr: str) -> dict[str, Any]:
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


def link_child(store: PaediatricStore, by: dict[str, Any], phone: str, child_id: str, same_as: str) -> dict[str, Any]:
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


def unlink_child(store: PaediatricStore, by: dict[str, Any], phone: str, child_id: str) -> dict[str, Any]:
    e, kid, problem = _family_child(store, phone, child_id)
    if problem or e is None:
        return {"error": problem or "This number is not registered."}
    if not store.unlink_child(kid.id):
        return {"error": "This child is not linked to another record."}
    store.audit("child_unlinked", sender_id=e["phone"], child_id=kid.id, detail=f"by {by['username']}")
    return {"ok": True}
