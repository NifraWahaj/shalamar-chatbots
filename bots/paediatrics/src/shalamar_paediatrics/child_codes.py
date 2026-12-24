"""
One sign-in code per child.

Each child Shalamar registers gets their own code (src/shalamar/codes.py: the platform issues and
keeps every programme's codes; a child is this programme's subject). The parent sends it from the
family's registered number; it works only from that number and only for that child, and is
used once. From then on the child is offered whenever the family starts a check. A child whose
code has not been accepted is not offered; staff can give a new code on the Patient Registry.

There is no family code: a number is let in only by one of its children's codes (the platform
reads them, src/shalamar/signup.py).

A child can also have further MR numbers (MR numbers are made from the phone number and name,
so one child can end up with several), and staff can mark two records as the same child. The
link is only recorded: nothing is merged or removed.
"""

from __future__ import annotations

from typing import Any

from shalamar import codes, settings
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.store import Child

WAITING, ACTIVE, EXPIRED = codes.WAITING, codes.ACTIVE, codes.EXPIRED
STATE_TEXT = {
    WAITING: "Waiting for code",
    ACTIVE: "Active",
    EXPIRED: "Code expired",
}


def state(store: Any, child_id: str) -> str:
    """Where a child's own code stands."""
    return codes.state(store, PROGRAMME, child_id)


def issue(store: Any, phone: str, child_id: str, by: str) -> str:
    """A fresh code for one child of the family with this number; the code itself, to show once."""
    return codes.issue(store, PROGRAMME, child_id, phone, by)


def qr_url(code: str) -> str:
    """What a child's QR code opens: WhatsApp, in a chat with the chatbot, the code already typed
    in (wa.me); the parent presses send. WhatsApp only: the web app is the backup, not offered.
    Blank when WHATSAPP_NUMBER is not set."""
    number = "".join(c for c in settings.get().whatsapp_number if c.isdigit())
    return f"https://wa.me/{number}?text={code}" if number else ""


def usable(store: Any, kids: list[Child]) -> list[Child]:
    """The children the family may check now."""
    return [k for k in kids if store.child_usable(k.id)]


def locked(store: Any, phone: str, but: str | None = None) -> list[Child]:
    """The family's children whose code is still waiting (or expired): not yet checkable."""
    return [
        k
        for k in store.children(store.household_for("phone", phone))
        if k.id != but and state(store, k.id) in (WAITING, EXPIRED)
    ]


def row(store: Any, kid: Any) -> dict[str, Any]:
    """What the Patient Registry shows about a child's code, MR numbers and link."""
    s = state(store, kid.id)
    same = store.child_same_as(kid.id)
    other = store.get_child(same) if same else None
    return {
        "code_state": s,
        "code_state_text": STATE_TEXT[s],
        "more_mrs": store.child_mrs(kid.id),
        "same_as": same,
        "same_as_name": other.label if other else None,
    }
