"""One family's messages are answered in the order they were sent, though each webhook is handled by
its own worker and a later one may be picked up first.

    uv run pytest tests/features/test_message_order.py
"""

from __future__ import annotations

import json
import threading
import time

import pytest
from platform_phone import PHONE, Phone

from shalamar import whatsapp

OTHER_PHONE = "923000007902"


@pytest.fixture
def phone(tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.ready({"sample"})
    phone.ready({"sample"}, OTHER_PHONE)
    phone.order = []
    handle = phone.router.handle
    monkeypatch.setattr(phone.router, "handle", lambda m, t: phone.order.append(m["id"]) or handle(m, t))
    return phone


def webhook(message_id: str, sent_at: int, sender: str = PHONE) -> bytes:
    message = {"from": sender, "id": message_id, "timestamp": str(sent_at), "type": "text", "text": {"body": "1"}}
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()


def late(monkeypatch, *ids: str, by: float = 0.3) -> None:
    """The workers of these messages are picked up late."""
    found = whatsapp.messages_in

    def slow(payload):
        messages = found(payload)
        if any(m.get("id") in ids for m in messages):
            time.sleep(by)
        return messages

    monkeypatch.setattr(whatsapp, "messages_in", slow)


def both(phone, first: bytes, second: bytes) -> None:
    workers = [threading.Thread(target=whatsapp.process, args=(phone.router, raw)) for raw in (first, second)]
    for worker in workers:
        worker.start()
        time.sleep(0.02)
    for worker in workers:
        worker.join()


def test_a_later_message_waits_for_an_earlier_one_picked_up_late(check, phone, monkeypatch):
    phone.store.note_arrived([("first", PHONE, 1000), ("second", PHONE, 1001)])
    late(monkeypatch, "first")
    both(phone, webhook("first", 1000), webhook("second", 1001))
    check("answered in the order sent", phone.order, ["first", "second"])
    check("both crossed off", phone.store.cut_off(), {})


def test_in_the_same_second_the_one_written_down_first_goes_first(check, phone, monkeypatch):
    phone.store.note_arrived([("first", PHONE, 1000)])
    phone.store.note_arrived([("second", PHONE, 1000)])
    late(monkeypatch, "first")
    both(phone, webhook("first", 1000), webhook("second", 1000))
    check("answered in the order written down", phone.order, ["first", "second"])


def test_another_family_does_not_wait(check, phone, monkeypatch):
    phone.store.note_arrived([("first", PHONE, 1000), ("theirs", OTHER_PHONE, 1001)])
    late(monkeypatch, "first")
    both(phone, webhook("first", 1000), webhook("theirs", 1001, OTHER_PHONE))
    check("the other family is answered first", phone.order, ["theirs", "first"])


def test_a_stuck_earlier_message_holds_a_family_up_only_so_long(check, phone, monkeypatch):
    monkeypatch.setattr(whatsapp, "EARLIER_WAIT_S", 0.2)
    phone.store.note_arrived([("stuck", PHONE, 1000), ("next", PHONE, 1001)])  # "stuck" is never handled
    started = time.monotonic()
    whatsapp.process(phone.router, webhook("next", 1001))
    check("answered", phone.order, ["next"])
    check("after the wait, not long after", 0.2 <= time.monotonic() - started < 2, True)


def test_a_message_with_no_time_waits_for_none(check, phone):
    phone.store.note_arrived([("first", PHONE, 1000)])
    whatsapp.handle_message(phone.router, {"from": PHONE, "id": "untimed", "type": "text", "text": {"body": "1"}})
    check("answered at once", phone.order, ["untimed"])
