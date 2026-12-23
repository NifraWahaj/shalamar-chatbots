"""A WhatsApp message delivered twice (Meta repeats deliveries as a matter of course) is answered
once, and leaves no write open on the database for everyone else (review H1, 23 Dec 2026).

    uv run pytest tests/features/test_repeated_delivery.py
"""

from __future__ import annotations

import threading

from shalamar.store import PlatformStore


def test_a_repeat_is_known_and_leaves_no_write_open(check, tmp_path):
    store = PlatformStore(tmp_path / "t.db")
    check("the first delivery is new", store.seen_message("wamid.1"), False)
    check("the repeat is known", store.seen_message("wamid.1"), True)
    check("no write left open", store.db.in_transaction, False)


def test_another_connection_can_still_write(check, tmp_path):
    store = PlatformStore(tmp_path / "t.db")
    store.seen_message("wamid.1")
    store.seen_message("wamid.1")
    other = PlatformStore(tmp_path / "t.db")
    other.db.execute("PRAGMA busy_timeout=500")
    out: list = []
    t = threading.Thread(target=lambda: out.append(other.seen_message("wamid.2")))
    t.start()
    t.join(5)
    check("another family's message is taken", out, [False])
