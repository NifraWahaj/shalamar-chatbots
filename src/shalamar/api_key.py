"""The key Shalamar's own system signs its requests with (bots/paediatrics/src/shalamar_paediatrics/staff/integration_api.py).

Shalamar's system needs to fetch a child's code so their staff can hand it over without
re-typing it from our pages. That endpoint must be reachable by them and by nobody else, so it
carries a key in a request header.

**Only a hash of the key is stored.** The key itself is shown once, when it is made, and never
again: a lost key is replaced, not recovered. That is the same rule as a child's code, and for
the same reason - a copy of the database must not be enough to act as Shalamar.

    uv run python tools/api_key.py new "Shalamar IT"   make one, shown once
    uv run python tools/api_key.py list                what exists, never the keys
    uv run python tools/api_key.py off <id>            switch one off

A key can be made and tested here without involving Shalamar; their IT only receives it when
they are ready to connect.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from typing import Any

HEADER = "X-API-Key"
# Long enough that guessing is hopeless, and URL-safe so it survives being pasted anywhere.
KEY_BYTES = 32
PREFIX = "shal_"
# What one key may ask for. A caller that goes over waits rather than being switched off: this
# is Shalamar's own system, and a burst while they test should not need us to fix anything.
PER_MINUTE = 60
_WINDOW = 60.0


def new_key() -> str:
    """A fresh key, to show once."""
    return PREFIX + secrets.token_urlsafe(KEY_BYTES)


def hashed(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def make(store: Any, name: str, by: str = "") -> tuple[str, str]:
    """A new key for `name`: the key itself (shown once) and its id."""
    key = new_key()
    key_id = store.add_api_key(name, hashed(key), by=by)
    store.audit("api_key_made", detail=f"{name} by {by or 'a command'}")
    return key, key_id


def revoke(store: Any, key_id: str, by: str = "") -> bool:
    done = store.revoke_api_key(key_id)
    if done:
        store.audit("api_key_revoked", detail=f"{key_id} by {by or 'a command'}")
    return done


def holder(store: Any, key: str | None) -> dict | None:
    """Whose key this is, or None for no key, a wrong key or one switched off.

    Looked up by hash, so a wrong key costs one indexed read and tells an attacker nothing
    about how wrong it was.
    """
    if not key:
        return None
    return store.api_key_by_hash(hashed(key))


class Limit:
    """A simple per-key cap: at most `per_minute` calls in any rolling minute.

    In memory, because there is one server and the cap exists to stop a loop in Shalamar's
    system hammering us, not to defend against a distributed attacker - the key already does
    that. A restart forgives the count, which is the right way round for a hospital.
    """

    def __init__(self, per_minute: int = PER_MINUTE) -> None:
        self.per_minute = per_minute
        self._calls: dict[str, list[float]] = {}

    def allows(self, key_id: str, now: float | None = None) -> bool:
        at = time.monotonic() if now is None else now
        recent = [t for t in self._calls.get(key_id, []) if at - t < _WINDOW]
        if len(recent) >= self.per_minute:
            self._calls[key_id] = recent
            return False
        recent.append(at)
        self._calls[key_id] = recent
        return True
