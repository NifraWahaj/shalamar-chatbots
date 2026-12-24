"""A message that never reached the family is shown on its case, in its own words, with why: one WhatsApp
refuses, one it reports days later, one that could not be sent at all (src/shalamar/router.py, `_not_sent`;
whatsapp.failed_later).

    uv run pytest tests/features/test_not_delivered.py
"""

from __future__ import annotations

import json

import pytest
from platform_phone import PHONE, Phone, words
from standin import SAMPLE

from shalamar import cases, plug, whatsapp
from shalamar.items import Item

CASE = f"c-{PHONE[-4:]}"
ANSWER = [
    Item("text", "one"),
    Item("choice", "two", options=({"id": "yes", "label": "Yes"},)),
    Item("location", place={"latitude": 31.5, "longitude": 74.3, "name": "Shalamar", "address": "Lahore"}),
]


@pytest.fixture
def phone(tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, [SAMPLE])
    phone.ready({"sample"})
    bot = phone.bots["sample"]
    bot.answer = ANSWER

    def handle(patient, text=None, *, message_id=None):
        bot.seen.setdefault(patient, []).append(text or "")
        return list(bot.answer)

    bot.handle, bot.case_of = handle, lambda patient: CASE
    return phone


def shown(phone) -> list[tuple[str, str | None]]:
    """What its case page shows as never delivered: the words, and why."""
    calls = plug.Calls(phone.loaded)
    page = cases.case_page(phone.store, calls, cases.Case("sample", CASE, "S-0001"))
    return [(m["text"], m["data"]["why"]) for m in page["conversation"] if m["kind"] == "not_sent"]


def reported(phone, about: str, message_id: str = "m1") -> None:
    status = {"id": message_id, "status": "failed", "recipient_id": PHONE, "errors": [{"code": 131026}],
              "biz_opaque_callback_data": about}  # fmt: skip
    payload = {"entry": [{"changes": [{"value": {"statuses": [status]}}]}]}
    whatsapp.process(phone.router, json.dumps(payload).encode())


def test_one_that_whatsapp_refuses(check, phone, monkeypatch):
    phone.say("chest pain")
    check("nothing to show when all of it went", shown(phone), [])
    monkeypatch.setattr(phone.router, "_send", lambda to, body: words(body) != "two")
    phone.say("again")
    check("the part that did not go, and no other", shown(phone), [("two", "WhatsApp did not accept it")])
    kept = phone.store.messages(CASE, "sample")
    check("in neither direction, so nothing reads it as sent or written",
          [m["direction"] for m in kept if m["kind"] == "not_sent"], ["none"])  # fmt: skip


def test_one_that_whatsapp_reports_later(check, phone):
    phone.say("chest pain")
    pin = next(b for b in phone.got if b["type"] == "location")["biz_opaque_callback_data"]
    last = phone.store.last_message_at(CASE, "sample")
    reported(phone, pin)
    reported(phone, pin)  # Meta sends a report again when unsure
    check("the part it was, once", shown(phone), [("Map pin: Shalamar", "WhatsApp error 131026")])
    check("the case is not newer for it", phone.store.last_message_at(CASE, "sample"), last)
    reported(phone, "reply:9999:0", "m2")
    reported(phone, "reply:x:y", "m3")
    check("one no longer kept changes nothing here", len(shown(phone)), 1)
    alerts = [a for a in phone.store.alerts() if a["kind"] == "send_failed"]
    check("and staff are alerted all the same", bool(alerts), True)


def test_one_that_could_not_be_sent_as_written(check, phone):
    phone.bots["sample"].answer = [Item("text", "x" * 5000), Item("text", "short")]
    phone.say("chest pain")
    ((text, why),) = shown(phone)
    check("the long one alone", (len(text), why), (5000, "it could not be sent as it was written"))


def test_a_sent_reply_is_kept_a_month(check, phone):
    phone.say("chest pain")
    db = phone.store.db
    db.execute("UPDATE reply SET done_at='2020-01-01T00:00:00+00:00' WHERE id=(SELECT MIN(id) FROM reply)")
    db.commit()
    before = db.execute("SELECT COUNT(*) FROM reply").fetchone()[0]
    phone.say("again")
    check("the old one goes as the next is sent", db.execute("SELECT COUNT(*) FROM reply").fetchone()[0], before)
    check("none is waiting", phone.store.replies_waiting("whatsapp", PHONE), [])
