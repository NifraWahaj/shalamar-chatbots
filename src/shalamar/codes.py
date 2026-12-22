"""
Sign-in codes, for every programme on the shared number.

Staff give a code for one subject of a programme (a child, for paediatrics) on the number the
family will write from. A code is 6 digits, valid for 24 hours, shown to staff once and kept only
as a hash salted with the number and the subject: it works only from that number and only for that
subject, and is used once.

A number is never given the same code as another of its codes still waiting, whatever the
programme, so a code sent is never two subjects' at once. The codes are not kept, so the new one is
tried against each waiting code's hash, and drawn again if it matches.
"""

from __future__ import annotations

import re
import secrets
from typing import Any

from shalamar import access as acc

WAITING, ACTIVE, EXPIRED = "waiting", "active", "expired"
DRAWS = 20  # a clash is about one in a million; twenty draws in a row is never


def hashed(phone: str, subject: str, code: str) -> str:
    return acc.hash_code(phone, subject, code)


def _live(row: dict) -> bool:
    deadline = acc._parse(row.get("otp_expires_at"))
    return bool(row.get("otp_hash")) and not row.get("verified_at") and (deadline is None or acc._now() <= deadline)


def issue(store: Any, programme: str, subject: str, phone: str, by: str) -> str:
    """A fresh code for one subject, on the number it will be sent from; the code itself, to show
    once. Never the same as another code waiting on that number."""
    others = [
        r for r in store.codes_waiting(phone) if _live(r) and (r["programme"], r["subject"]) != (programme, subject)
    ]
    for _ in range(DRAWS):
        code = acc.new_code()
        if not any(r["otp_hash"] == hashed(phone, r["subject"], code) for r in others):
            break
    else:  # pragma: no cover - twenty clashes in a row
        raise RuntimeError("could not draw a code that no other waiting code on this number has")
    store.set_code(programme, subject, hashed(phone, subject, code), acc.otp_expiry(), phone=phone, by=by)
    return code


def state(store: Any, programme: str, subject: str) -> str:
    """Where a subject's code stands."""
    row = store.code(programme, subject)
    if row is None:
        return EXPIRED  # never given a code: staff give one (New code)
    if row.get("verified_at"):
        return ACTIVE
    until = acc._parse(row.get("otp_expires_at"))
    return EXPIRED if until is None or until <= acc._now() else WAITING


def matching(store: Any, phone: str, code: str) -> list[dict]:
    """The waiting codes on this number that this is (one at most: see issue)."""
    supplied = "".join(c for c in (code or "") if c.isdigit())
    if len(supplied) != acc.OTP_DIGITS:
        return []
    return [
        r
        for r in store.codes_waiting(phone)
        if _live(r) and secrets.compare_digest(r["otp_hash"], hashed(phone, r["subject"], supplied))
    ]


def accept(store: Any, phone: str, row: dict, channel: str) -> None:
    """The code was right: its subject can be used, and the number is let in."""
    store.accept_code(row["programme"], row["subject"])
    record = store.enrolment(phone)
    if acc.state_of(record) == acc.AWAITING_OTP:
        store.grant_access(phone)
        store.audit("access_granted", channel=channel, sender_id=phone, detail=(record or {}).get("mr_number", ""))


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
