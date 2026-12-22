"""
Who is allowed to use the assistant.

Only registered Shalamar patients can use it. A family is registered by
staff, sends a one-time code, and then has access for the whole pilot, with no end date.
Staff can switch a number off at any time.

The states a number can be in:

  unknown        nobody has enrolled it - politely turned away
  awaiting_otp   enrolled, code not yet entered
  active         verified
  disabled       enrolled but switched off by Shalamar

A registered number (waiting for its code, active or switched off) that writes an
emergency gets the emergency reply whatever its state: a caregiver saying the child is
not breathing is not told to send a code. That check runs before this one. A number
nobody registered gets only the "please register" reply, even for an emergency
(Nifra, 22 Dec 2026).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from shalamar import auth

OTP_DIGITS = 6
OTP_VALID_HOURS = 24  # how long a code may be used for
UNKNOWN, AWAITING_OTP, ACTIVE, DISABLED = ("unknown", "awaiting_otp", "active", "disabled")

# Guessing a code: the same limit on both channels, and the same sentence, so that the web
# app and WhatsApp cannot be played off against each other. The staff sign-in has used these
# numbers since the beginning (src/shalamar/auth.py).
MAX_CODE_TRIES = auth.MAX_FAILURES  # wrong codes before this number cannot try again...
CODE_LOCK_MINUTES = auth.LOCK_MINUTES  # ...for this long
TOO_MANY_TRIES = (
    f"Too many tries. Please wait {CODE_LOCK_MINUTES} minutes and try again, "
    "or call Shalamar on 042-111-205-205 for help."
)


def _now() -> datetime:
    return datetime.now(UTC)


def _parse(stamp: str | None) -> datetime | None:
    if not stamp:
        return None
    moment = datetime.fromisoformat(stamp)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def new_code() -> str:
    """A fresh one-time code. Shown to staff once, never stored as itself."""
    return f"{secrets.randbelow(10**OTP_DIGITS):0{OTP_DIGITS}d}"


def hash_child_code(phone: str, child_id: str, code: str) -> str:
    """A child's own code: salted with the number and the child, so it works only from the
    family's registered phone, and only for that child."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return hashlib.sha256(f"{digits}:{child_id}:{code}".encode()).hexdigest()


def child_code_matches(row: dict | None, phone: str, child_id: str, supplied: str) -> bool:
    """True only if this is the child's code, not yet used and not expired."""
    stored = (row or {}).get("otp_hash")
    if not stored:
        return False
    deadline = _parse((row or {}).get("otp_expires_at"))
    if deadline and _now() > deadline:
        return False
    supplied = "".join(c for c in (supplied or "") if c.isdigit())
    if len(supplied) != OTP_DIGITS:
        return False
    return secrets.compare_digest(stored, hash_child_code(phone, child_id, supplied))


def otp_expiry(hours: int = OTP_VALID_HOURS) -> str:
    return (_now() + timedelta(hours=hours)).isoformat(timespec="seconds")


def state_of(enrolment: dict | None) -> str:
    if not enrolment:
        return UNKNOWN
    if not enrolment.get("enabled"):
        return DISABLED

    if enrolment.get("verified_at"):
        return ACTIVE
    return AWAITING_OTP


# Said before the family has chosen a language, so in English and Urdu in one message.
SEND_CODE = "Please send your Shalamar code.\nبراہ کرم شالامار کا کوڈ بھیجیں۔"
WRONG_CODE = (
    "That code didn't work. Check it or call 042-111-205-205.\n"
    "یہ کوڈ درست نہیں۔ دوبارہ دیکھیں یا 042-111-205-205 پر کال کریں۔"
)


def looks_like_code(text: str) -> bool:
    digits = "".join(c for c in (text or "") if c.isdigit())
    return len(digits) == OTP_DIGITS and len(text.strip()) <= OTP_DIGITS + 4
