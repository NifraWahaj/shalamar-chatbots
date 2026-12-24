"""A chatbot's reply is kept with its answer until it has gone: one the service was stopped before
sending goes when it starts again, and staff are told (src/shalamar/router.py, store/replies.py).

    uv run pytest tests/features/test_reply_after_a_stop.py
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone, words
from standin import SAMPLE

from shalamar import whatsapp
from shalamar.items import Item, from_json, to_json
from shalamar.router import NEVER_SENT, NOT_AVAILABLE, SENT_LATE, Outbox


class Killed(BaseException):
    """The service was killed, there and then."""


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setattr(whatsapp, "APP_SECRET", "")
    phone = Phone(tmp_path, monkeypatch, [SAMPLE])
    phone.ready({"sample"})
    phone.bot = phone.bots["sample"]
    phone.bot.handle = lambda patient, text=None, *, message_id=None: [
        Item("text", f"one: {text}"), Item("text", f"two: {text}"),
        Item("choice", f"three: {text}", options=({"id": "yes", "label": "Yes"},)),
    ]  # fmt: skip
    phone.web = TestClient(whatsapp.create_app(phone.router))
    return phone


def arrives(phone, text: str, message_id: str) -> None:
    message = {"from": PHONE, "id": message_id, "type": "text", "text": {"body": text}}
    phone.web.post("/", json={"entry": [{"changes": [{"value": {"messages": [message]}}]}]})


def killed(phone, monkeypatch, after: int, act, *, gone: bool = False) -> list[str]:
    """`act`, with the service killed once `after` messages have gone (`gone`: the next one reached
    WhatsApp, but the service never knew); what the family had got."""
    got, normal = [], phone.router._send

    def send(to, body):
        if len(got) == after:
            if gone:
                got.append(words(body))
            raise Killed
        got.append(words(body))
        return True

    monkeypatch.setattr(phone.router, "_send", send)
    with pytest.raises(Killed):
        act()
    monkeypatch.setattr(phone.router, "_send", normal)
    return got


def starts_again(phone) -> list[str]:
    start = len(phone.got)
    whatsapp.after_a_stop(phone.router, phone.store.cut_off(), phone.store.numbers_waiting("whatsapp"))
    return [words(b) for b in phone.got[start:]]


def alerts(phone) -> list[str]:
    return [r["title"] for r in phone.store.db.execute("SELECT title FROM alert ORDER BY id")]


def nothing_left(phone) -> bool:
    return not phone.store.numbers_waiting("whatsapp") and not phone.store.cut_off()


ANSWER = ["one: hello", "two: hello", "three: hello"]


def test_nothing_is_left_after_an_ordinary_answer(check, phone):
    arrives(phone, "hello", "m1")
    check("sent once", [words(b) for b in phone.got], ANSWER)
    check("nothing left, no alert", (nothing_left(phone), alerts(phone)), (True, []))


@pytest.mark.parametrize("after", [0, 1, 2])
def test_the_rest_goes_when_the_service_starts_again(check, phone, monkeypatch, after):
    got = killed(phone, monkeypatch, after, lambda: arrives(phone, "hello", "m1"))
    check("part of it had gone", got, ANSWER[:after])
    check("the rest goes, and no apology", starts_again(phone), ANSWER[after:])
    check("staff are told", alerts(phone), [SENT_LATE])
    check("once", (starts_again(phone), nothing_left(phone)), ([], True))


def test_one_that_whatsapp_refused_goes_at_the_next_start(check, phone, monkeypatch):
    """The restart begins at the message that did not go, so that staff are never told it was sent."""
    normal, tried = phone.router._send, []

    def send(to, body):
        tried.append(words(body))
        if len(tried) == 3:
            raise Killed
        return len(tried) != 2  # the second is refused

    monkeypatch.setattr(phone.router, "_send", send)
    with pytest.raises(Killed):
        arrives(phone, "hello", "m1")
    monkeypatch.setattr(phone.router, "_send", normal)
    check("from the refused one on", starts_again(phone), ANSWER[1:])
    check("staff are told", alerts(phone), [SENT_LATE])


def test_killed_as_whatsapp_took_it(check, phone, monkeypatch):
    got = killed(phone, monkeypatch, 1, lambda: arrives(phone, "hello", "m1"), gone=True)
    check("two had reached the family", got, ANSWER[:2])
    check("that one goes twice, never none", starts_again(phone), ANSWER[1:])


def test_a_message_that_was_never_answered_still_gets_the_apology(check, phone, monkeypatch):
    killed(phone, monkeypatch, 1, lambda: arrives(phone, "hello", "m1"))
    phone.store.note_arrived([("m2", PHONE)])
    check("the answer, then the apology", starts_again(phone), [*ANSWER[1:], NOT_AVAILABLE])
    check("nothing left", nothing_left(phone), True)


def test_a_new_message_gets_the_old_answer_first(check, phone, monkeypatch):
    killed(phone, monkeypatch, 2, lambda: arrives(phone, "hello", "m1"))
    arrives(phone, "again", "m2")
    said = [words(b) for b in phone.got]
    check("in order", said, ["three: hello", "one: again", "two: again", "three: again"])
    check("and nothing is left for the start", starts_again(phone), [])


def test_not_to_a_family_whose_chatbot_was_stopped_since(check, phone, monkeypatch):
    killed(phone, monkeypatch, 0, lambda: arrives(phone, "hello", "m1"))
    phone.store.hold(phone.store.family_of("whatsapp", PHONE), "sample", by="staff")
    check("nothing goes", starts_again(phone), [])
    check("staff are asked to phone", (alerts(phone), nothing_left(phone)), ([NEVER_SENT], True))


def test_not_a_day_later(check, phone, monkeypatch):
    killed(phone, monkeypatch, 0, lambda: arrives(phone, "hello", "m1"))
    monkeypatch.setattr(phone.router, "_now", lambda: datetime.now(UTC) + timedelta(hours=25))
    check("nothing goes", starts_again(phone), [])
    check("staff are asked to phone", alerts(phone), [NEVER_SENT])


def test_sign_up_too(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, [SAMPLE])
    phone.register({"sample"})
    code = phone.code("sample")
    killed(phone, monkeypatch, 0, lambda: phone.say(code))
    check("the code was accepted, so its answer goes", len(starts_again(phone)) > 0, True)


def test_a_scheduled_message_and_what_it_changes(check, phone, monkeypatch):
    """What a round changes as it starts something is saved with the message, never without it."""
    asked = []

    def start():
        phone.store.set_family_read_aloud(PHONE, False)
        asked.append(1)
        return [Item("text", "How is it today?")]

    outbox = Outbox(phone.router, "sample")
    killed(phone, monkeypatch, 0, lambda: outbox.send(PHONE, start))
    check("asked", (len(asked), phone.store.family_read_aloud(PHONE)), (1, False))
    check("sent at the start", starts_again(phone), ["How is it today?"])

    def fails():
        phone.store.set_family_read_aloud(PHONE, True)
        raise RuntimeError("broke")

    with pytest.raises(RuntimeError):
        outbox.send(PHONE, fails)
    check("neither", (phone.store.family_read_aloud(PHONE), nothing_left(phone)), (False, True))


def test_removed_with_the_family(check, phone, monkeypatch):
    killed(phone, monkeypatch, 0, lambda: arrives(phone, "hello", "m1"))
    phone.store.forget_phone(PHONE)
    check("gone", nothing_left(phone), True)


def test_items_come_back_as_they_were(check, tmp_path):
    clip = tmp_path / "clip.mp4"
    sent = [
        Item("video", "words", file=clip, lang="ur"), Item("location", place={"latitude": 1.5}),
        Item("choice", "Which?", options=[{"id": "1", "label": "ہاں"}], as_list=True, section="S", question="q"),
    ]  # fmt: skip
    check("each", from_json(to_json(sent)), sent)


def test_a_staff_message_is_not_lost(check, phone, monkeypatch):
    class Over(BaseException):
        pass

    def over(_seconds):
        raise Over

    phone.store.queue_out("whatsapp", PHONE, "Dr. Ali will call you.")

    def die(*a, **k):
        raise Killed

    monkeypatch.setattr(whatsapp, "send", die)
    with pytest.raises(Killed):
        whatsapp.deliver_outbox(phone.store)
    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append(words(body)))
    monkeypatch.setattr(whatsapp.time, "sleep", over)
    for _ in range(2):
        with pytest.raises(Over):
            whatsapp.deliver_outbox(phone.store)
    check("sent when it starts again, once", sent, ["Dr. Ali will call you."])
