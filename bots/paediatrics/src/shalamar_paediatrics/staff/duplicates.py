"""Whether a child being registered is already on record: the same MR number, or the same child entered twice.

Until the EMR is linked there is no identifier every child has. A child with the same date of birth and a similar
name is probably the same child (the father registered separately from the mother). It can't be certain - two
children can share both - so staff are warned and decide; going ahead anyway is recorded in the audit log.
"""

from __future__ import annotations

from datetime import date
from difflib import SequenceMatcher
from typing import Any

from shalamar_paediatrics.store import Child, PaediatricStore


def mr_taken(
    store: PaediatricStore, children: list[dict[str, Any]], home: str | None = None, except_child: str | None = None
) -> str | None:
    """A child MR number already on record in another family (or for another child):
    the message to show, pointing to that family. MR numbers are optional until the EMR
    is connected, so only the ones given are checked."""
    for c in children:
        if not c.get("mr"):
            continue
        found = store.child_with_mr(c["mr"])  # its first MR number, or a further one
        kid = store.get_child(found) if found else None
        if kid is None or kid.id == except_child:
            continue
        mr = store.mr_as_kept(kid.id, c["mr"])
        if home is not None and kid.household_id == home and except_child is None:
            return f"{kid.label} ({mr}) is already registered in this family."
        shown = ", ".join(_short(_numbers_of(store, kid))) or "another number"
        return (
            f"{kid.label} ({mr}) is already registered, with {shown}. "
            f"Find that family in the list and use Add child there."
        )
    return None


_TITLES = {"muhammad", "mohammad", "muhammed", "mohammed", "mohd", "md", "m", "syed", "baby", "bibi", "sheikh"}


def _skeleton(word: str) -> str:
    """First letter plus the consonants, ignoring h, w and y: Ayesha, Aisha and Aysha
    all become "as"; Fatima and Fatma both become "ftm"."""
    w = "".join(ch for ch in word.lower() if ch.isalpha())
    return (w[:1] + "".join(ch for ch in w[1:] if ch not in "aeiouhwy")) if w else ""


def similar_names(a: str, b: str) -> bool:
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


def possible_duplicates(
    store: PaediatricStore, children: list[dict[str, Any]], except_child: str | None = None
) -> list[dict[str, Any]]:
    """Children already on record with the same date of birth and a similar name."""
    out = []
    for c in children:
        for kid in store.registered_on(c["dob"]):
            if kid.id == except_child or not similar_names(c["name"], kid.label):
                continue
            numbers = _numbers_of(store, kid)
            out.append(
                {
                    "id": kid.id,
                    "name": kid.label,
                    "dob": kid.dob,
                    "entered": c["name"],
                    "family": numbers[0]["phone"] if numbers else "",
                    "numbers": _short(numbers),
                }
            )
    return out


def duplicate_reply(dups: list[dict[str, Any]]) -> dict[str, Any]:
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


def keep_override(store: PaediatricStore, by: dict[str, Any], phone: str, dups: list[dict[str, Any]]) -> None:
    """Staff went ahead although the child may be on record already: kept in the Audit Log, which holds IDs only
    (audit_log.py), so the child already on record is named by its id."""
    store.audit(
        "duplicate_overridden",
        sender_id=phone,
        detail=f"{{words}} by {by['username']}",
        words=", ".join(f"{d['entered']} / born:{d['id']}" for d in dups),
    )


def _numbers_of(store: PaediatricStore, kid: Child) -> list[dict[str, Any]]:
    return list(store.family_phones(kid.household_id))


def _short(numbers: list[dict[str, Any]]) -> list[str]:
    """Each number as staff see it here: "0300 ...4567 (Mother)"."""
    return [
        f"0{p['phone'][2:5]} ...{p['phone'][-4:]}" + (f" ({p['relation']})" if p["relation"] else "") for p in numbers
    ]
