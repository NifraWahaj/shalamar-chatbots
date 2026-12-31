"""A message Meta was told we received is never lost without a word: if the service is killed before
handling it, the family is told when it starts again and staff are asked to phone (review L1,
23 Dec 2026).

    uv run pytest tests/features/test_cut_off_by_a_stop.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone, words

from shalamar import whatsapp
from shalamar.router import COULD_NOT_ANSWER, NOT_AVAILABLE


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setattr(whatsapp, "APP_SECRET", "")
    phone = Phone(tmp_path, monkeypatch)
    phone.ready({"sample"})
    phone.web = TestClient(whatsapp.create_app(phone.router))
    return phone


def deliver(phone, *ids: str, kind: str = "text", sender: str = PHONE) -> int:
    messages = [{"from": sender, "id": i, "type": kind, kind: {"body": "hello there"}} for i in ids]
    return phone.web.post("/", json={"entry": [{"changes": [{"value": {"messages": messages}}]}]}).status_code


def left(phone) -> list[str]:
    return [i for ids in phone.store.cut_off().values() for i in ids]


def alerts(phone) -> int:
    return phone.store.db.execute("SELECT COUNT(*) FROM alert WHERE title=?", (COULD_NOT_ANSWER,)).fetchone()[0]


def test_an_ordinary_message_leaves_nothing(check, phone):
    check("received", deliver(phone, "m1"), 200)
    check("answered", bool(phone.got), True)
    check("crossed off", left(phone), [])


def test_killed_before_handling(check, phone, monkeypatch):
    monkeypatch.setattr(whatsapp, "process", lambda router, raw: None)  # killed: the work never ran
    deliver(phone, "m1", "m2")
    deliver(phone, "m3", sender="923000007902")
    check("nothing sent before the stop", phone.got, [])
    check("known", left(phone), ["m1", "m2", "m3"])
    row = dict(phone.store.db.execute("SELECT * FROM arrived WHERE id='m1'").fetchone())
    check("never its words", (sorted(row), "hello" in str(row)), (["at", "id", "sender_id", "sent_at"], False))
    whatsapp.after_a_stop(phone.router, phone.store.cut_off(), [])
    check("each family told once", [words(b) for b in phone.got], [NOT_AVAILABLE, NOT_AVAILABLE])
    check("staff asked to phone, for each", alerts(phone), 2)
    check("and only once", left(phone), [])


def test_killed_part_way(check, phone, monkeypatch):
    class Killed(BaseException):
        pass

    def die(*args):
        raise Killed

    monkeypatch.setattr(phone.router, "handle", die)
    with pytest.raises(Killed):
        deliver(phone, "m1")
    check("already marked as seen, still known", (phone.store.seen_message("m1"), left(phone)), (True, ["m1"]))


def test_a_failure_is_crossed_off(check, phone, monkeypatch):
    def fail(*args):
        raise RuntimeError("broke")

    monkeypatch.setattr(phone.router, "handle", fail)
    deliver(phone, "m1")
    check("told there and then", ([words(b) for b in phone.got], left(phone)), ([NOT_AVAILABLE], []))


def test_not_written_down_is_not_received(check, phone, monkeypatch):
    def full(messages):
        raise OSError("disk full")

    monkeypatch.setattr(phone.store, "note_arrived", full)
    check("Meta sends it again", (deliver(phone, "m1"), phone.got), (503, []))


def test_a_reaction_is_not_waited_for(check, phone, monkeypatch):
    monkeypatch.setattr(whatsapp, "process", lambda router, raw: None)
    deliver(phone, "m1", kind="reaction")
    check("nothing to answer", left(phone), [])


def test_removed_with_the_family(check, phone):
    phone.store.note_arrived([("m1", PHONE)])
    phone.store.forget_phone(PHONE)
    check("gone", left(phone), [])
