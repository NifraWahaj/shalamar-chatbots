"""When a plugged-in chatbot does not fit, or fails on a family's message: the app refuses to start
with it, a reply the router cannot send is alerted rather than dropped, and the "could not answer"
alert goes to the staff of the chatbot that failed.

uv run pytest tests/features/test_bot_failures.py
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from test_router import PHONE, SAMPLE, FakeBot, Phone, sample_programme  # noqa: F401 - the stand-in programme

from shalamar import router, web, whatsapp


@dataclass
class Item:
    kind: str
    text: str
    file: Path | None = None


def _alerts(store, kind):
    return [(a["programme"], a["title"]) for a in store.alerts() if a["kind"] == kind]


# ---------------------------------------------------------------- start-up check
class NoFinished:
    def handle(self, patient, text=None, *, message_id=None):
        return []

    def open(self, patient):
        return []


class OldHandle(NoFinished):
    def handle(self, patient):  # no text, no message_id
        return []

    def finished(self, patient):
        return False


@pytest.mark.parametrize(
    ("name", "bot", "says"),
    [
        (SAMPLE, NoFinished(), "has no finished()"),
        (SAMPLE, OldHandle(), "handle() does not take the router's arguments"),
        ("asthma", FakeBot(), "not a programme on the menu"),
        ("paediatrics", FakeBot(), "not a programme on the menu"),
    ],
)
def test_a_bot_that_does_not_fit_stops_the_app_starting(check, tmp_path, monkeypatch, name, bot, says):
    phone = Phone(tmp_path, monkeypatch, enrol=False)
    with pytest.raises(TypeError) as refused:
        router.Router(
            phone.conv, {name: bot}, channel=whatsapp.CHANNEL, paediatrics=print,
            paediatric_replies=print, send=print, upload=print,
        )  # fmt: skip
    check("with a clear reason", says in str(refused.value), True)


def test_the_bots_the_service_is_built_with_pass(check, tmp_path):
    built = whatsapp.make_router(web.make_conversation(tmp_path / "triage.db"))
    check("the real router starts, with no other chatbot plugged in yet", sorted(built.bots), [])


# ---------------------------------------------------------------- a reply that cannot be sent
class BrokenReply(FakeBot):
    def __init__(self, items):
        super().__init__()
        self.items = items

    def handle(self, patient, text=None, *, message_id=None):
        return self.items


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        (Item("sticker", "hi"), "kind 'sticker'"),
        (Item("text", "  "), "a text with no words"),
        (Item("voice", "", Path("/no/such/file.ogg")), "a voice note with no file to send"),
        (Item("video", "watch", None), "a video with no file to send"),
    ],
)
def test_a_reply_the_router_cannot_send_is_alerted_not_dropped(check, tmp_path, monkeypatch, item, problem):
    bot = BrokenReply([Item("text", "before"), item, Item("text", "after")])
    phone = Phone(tmp_path, monkeypatch, bot=bot)
    phone.store.set_programmes(PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    phone.say("2")
    check("the rest still reaches the family", phone.say("yes"), ["before", "after"])
    check("its programme's staff are alerted", _alerts(phone.store, "bad_reply"), [(SAMPLE, router.BROKEN_ITEM)])
    detail = next(a["detail"] for a in phone.store.alerts() if a["kind"] == "bad_reply")
    check("saying what was wrong", (detail.startswith(f"{SAMPLE} chatbot: "), problem in detail), (True, True))


def test_a_good_voice_note_is_not_alerted(check, tmp_path, monkeypatch):
    note = tmp_path / "note.ogg"
    note.write_bytes(b"OggS")
    phone = Phone(tmp_path, monkeypatch, bot=BrokenReply([Item("voice", "", note)]))
    phone.store.set_programmes(PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    phone.say("2")
    check("sent", phone.say("yes"), ["(audio)"])
    check("no alert", _alerts(phone.store, "bad_reply"), [])


# ---------------------------------------------------------------- the could-not-answer alert
class Crashes(FakeBot):
    def handle(self, patient, text=None, *, message_id=None):
        raise RuntimeError("the sample chatbot broke")


def _through_the_webhook(phone, monkeypatch, text, n):
    monkeypatch.setattr(whatsapp, "ROUTER", phone.router)
    message = {"from": PHONE, "id": f"wamid.F{n}", "type": "text", "text": {"body": text}}
    whatsapp.process(phone.conv, json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode())


def test_a_chatbot_failure_alerts_its_own_staff(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Crashes())
    phone.store.set_programmes(PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    phone.say("2")
    _through_the_webhook(phone, monkeypatch, "yes", 1)
    check("filed under its programme only", [p for p, _ in _alerts(phone.store, "error")], [SAMPLE])
    paediatric = phone.store.alerts(programmes={"paediatrics"})
    check("paediatric staff do not see it", [a for a in paediatric if a["kind"] == "error"], [])


def test_a_failure_before_any_chatbot_alerts_every_programme_of_the_number(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")

    def menu_breaks(sender):
        raise RuntimeError("the menu broke")

    monkeypatch.setattr(phone.router, "_menu", menu_breaks)
    _through_the_webhook(phone, monkeypatch, "hello", 2)
    check(
        "both programmes' staff", sorted(p for p, _ in _alerts(phone.store, "error")), sorted(["paediatrics", SAMPLE])
    )


def test_a_paediatric_failure_still_alerts_paediatric_staff(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    phone.say("1")

    def breaks(conv, message):
        raise RuntimeError("the paediatric chatbot broke")

    monkeypatch.setattr(whatsapp, "_paediatrics", breaks)
    phone.router._paediatrics = lambda m: breaks(phone.conv, m)
    _through_the_webhook(phone, monkeypatch, "cough", 3)
    check("filed under paediatrics", [p for p, _ in _alerts(phone.store, "error")], ["paediatrics"])
