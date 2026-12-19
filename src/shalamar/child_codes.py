"""
One sign-in code per child.

Each child Shalamar registers gets their own 6-digit code, valid for 24 hours, shown to staff
once and kept only as a hash. The parent sends it from the
family's registered number; it works only from that number and only for that child, and is
used once. From then on the child is offered whenever the family starts a check. A child whose
code has not been accepted is not offered; staff can give a new code on the Patient Registry.

There is no family code: a number is let in only by one of its children's codes.

A child can also have further MR numbers (MR numbers are made from the phone number and name,
so one child can end up with several), and staff can mark two records as the same child. The
link is only recorded: nothing is merged or removed.
"""

from __future__ import annotations

import re
from typing import Any

from shalamar import access as acc
from shalamar import settings

WAITING, ACTIVE, EXPIRED = "waiting", "active", "expired"
STATE_TEXT = {
    WAITING: "Waiting for code",
    ACTIVE: "Active",
    EXPIRED: "Code expired",
}


def state(store: Any, child_id: str) -> str:
    """Where a child's own code stands."""
    row = store.child_access(child_id)
    if row is None:
        return EXPIRED  # never given a code: staff give one (New code)
    if row.get("verified_at"):
        return ACTIVE
    until = acc._parse(row.get("otp_expires_at"))
    return EXPIRED if until is None or until <= acc._now() else WAITING


def issue(store: Any, phone: str, child_id: str, by: str) -> str:
    """A fresh code for one child of the family with this number; the code itself, to show once."""
    code = acc.new_code()
    store.set_child_code(child_id, acc.hash_child_code(phone, child_id, code), acc.otp_expiry(), by=by)
    return code


def qr_url(code: str) -> str:
    """What a child's QR code opens: WhatsApp, in a chat with the chatbot, the code already typed
    in (wa.me); the parent presses send. WhatsApp only: the web app is the backup, not offered.
    Blank when WHATSAPP_NUMBER is not set."""
    number = "".join(c for c in settings.get().whatsapp_number if c.isdigit())
    return f"https://wa.me/{number}?text={code}" if number else ""


def usable(store: Any, kids: list) -> list:
    """The children the family may check now."""
    return [k for k in kids if store.child_usable(k.id)]


def codes_in(text: str) -> list[str]:
    """The codes in a message that is only codes: "123456", "123 654321", or several at once
    ("123456 654321", "123456, 654321", one per line, "123456 and 654321", Urdu digits and
    commas). Anything else in it: none.

    At most MAX_TRIES of them. A WhatsApp message holds 4096 characters, which is 585 codes,
    and every one of them used to be tried: that alone is enough to guess a six-digit code in
    about 1,700 messages. A family sends one code per child, so reading the first few costs
    them nothing.
    """
    t = re.sub(r"(?i)(?<!\w)(and|or|aur|اور)(?!\w)", " ", text or "")
    # The words parents put around a code ("my code is 397242", "mera code 397242 hai").
    t = re.sub(r"(?i)(?<!\w)(my|the|code|codes|is|mera|meri|hai|ye|yeh|کوڈ|میرا|ہے|یہ)(?!\w)", " ", t)
    if re.search(r"[^\d\s,;:.\-/&+،؛]", t):
        return []
    digits = "".join(str(int(c)) for c in t if c.isdigit())  # Urdu digits as 0-9
    if not digits or len(digits) % acc.OTP_DIGITS:
        return []
    found = [digits[i : i + acc.OTP_DIGITS] for i in range(0, len(digits), acc.OTP_DIGITS)]
    return found[: acc.MAX_CODE_TRIES]


def locked(store: Any, phone: str, but: str | None = None) -> list:
    """The family's children whose code is still waiting (or expired): not yet checkable."""
    return [
        k
        for k in store.children(store.household_for("phone", phone))
        if k.id != but and state(store, k.id) in (WAITING, EXPIRED)
    ]


def match(store: Any, phone: str, text: str) -> Any | None:
    """The family's child whose waiting code this is, or None."""
    if not acc.looks_like_code(text):
        return None
    for kid in store.children(store.household_for("phone", phone)):
        if acc.child_code_matches(store.child_access(kid.id), phone, kid.id, text):
            return kid
    return None


def accept(store: Any, phone: str, kid: Any, channel: str) -> None:
    """The child's code was right: the child can be checked, and the number is let in."""
    store.accept_child_code(kid.id)
    record = store.enrolment(phone)
    if acc.state_of(record) == acc.AWAITING_OTP:
        store.grant_access(phone)
        store.audit("access_granted", channel=channel, sender_id=phone, detail=(record or {}).get("mr_number", ""))
    store.audit("child_code_accepted", channel=channel, sender_id=phone, child_id=kid.id, detail=kid.label)


def row(store: Any, kid: Any) -> dict:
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
