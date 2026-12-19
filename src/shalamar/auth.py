"""
Staff accounts for the clinician pages: passwords, sessions, roles.

Standard library only. Passwords are stored as a salted PBKDF2-SHA256 hash
with a high iteration count, never as themselves; session tokens are random
and stored only as a hash, so the database alone cannot be used to sign in.

Roles, each including everything below it:
    viewer - read the clinician view (clinicians reviewing conversations)
    staff  - also stop/resume the assistant, send staff messages, register families
    admin  - also add and manage staff accounts

This is our own login because there is no access to Shalamar's systems.
If their IT later offers single sign-on, it replaces `check_password` and
the login page; sessions, roles and every page stay as they are.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

ITERATIONS = 240_000
SESSION_IDLE_HOURS = 8  # signed out after this long without activity
MAX_FAILURES = 5  # wrong passwords before the account is locked...
LOCK_MINUTES = 15  # ...for this long
MIN_PASSWORD = 10


def _now() -> datetime:
    return datetime.now(UTC)


def stamp(moment: datetime | None = None) -> str:
    return (moment or _now()).isoformat(timespec="seconds")


def parse(text: str | None) -> datetime | None:
    if not text:
        return None
    m = datetime.fromisoformat(text)
    return m if m.tzinfo else m.replace(tzinfo=UTC)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, AttributeError):
        return False


def password_problem(password: str) -> str | None:
    """Why a new password is not acceptable, or None."""
    if len(password or "") < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if password.lower() in {"password123", "shalamar123", "1234567890", "qwertyuiop"}:
        return "That password is too easy to guess."
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def idle_expiry() -> str:
    return stamp(_now() + timedelta(hours=SESSION_IDLE_HOURS))


def lock_until() -> str:
    return stamp(_now() + timedelta(minutes=LOCK_MINUTES))


def is_locked(staff: dict) -> bool:
    until = parse(staff.get("locked_until"))
    return bool(until and _now() < until)


def expired(when: str | None) -> bool:
    moment = parse(when)
    return moment is None or _now() >= moment
