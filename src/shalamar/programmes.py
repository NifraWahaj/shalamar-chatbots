"""
One staff portal for every chatbot on the shared number: the programmes, who sees which, and the
one case list (agreed with Nifra, 22 Dec 2026).

- Each programme numbers its own cases (P-0001 for paediatrics).
- Lists show initials and the case number; the full name and MR number are only on the case
  page, and opening it is recorded in the Audit Log.
- Each staff account works in one or more programmes and sees only their cases and alerts.
  Administrators (system_admin) see every programme.
"""

from __future__ import annotations

from typing import Any

from shalamar import admin

PAEDIATRICS = "paediatrics"
PROGRAMMES = (PAEDIATRICS,)
NAMES = {PAEDIATRICS: "Child's illness"}
PREFIX = {PAEDIATRICS: "P"}


# ---- who sees what -------------------------------------------------------------------------


def parse(text: str | None) -> list[str]:
    """A stored list ("paediatrics,...") as the programmes it names, in the usual order; a name no
    loaded programme has is left out."""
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


def set_programmes(store: Any, by: dict, phone: str, chosen: list[str]) -> dict:
    """The programmes a registered number may use (the Patient Registry)."""
    want = set(parse(",".join(chosen)))
    if not store.enrolment(phone):
        return {"error": "This number is not registered."}
    if not want:
        return {"error": "Choose at least one programme."}
    store.set_programmes(phone, want)
    store.audit("programmes_changed", sender_id=phone, detail=f"{', '.join(sorted(want))} by {by['username']}")
    return {"ok": True}


# ---- the case list ---------------------------------------------------------------------------


def _numbers(store: Any, programme: str, refs: list[str]) -> dict[str, str]:
    return {ref: case_number(programme, n) for ref, n in store.case_numbers(programme, refs).items()}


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
                }
            )
    return sorted(rows, key=lambda r: r["started_at"] or "", reverse=True)
