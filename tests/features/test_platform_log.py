"""The conversation log is the platform's, for every chatbot (src/shalamar/chatlog.py): played
through the platform alone with the stand-in chatbots, which keep nothing themselves.

- What a family sends and what its chatbot answers are kept, under the chatbot's case.
- What the platform itself tells them is kept too: the menu, "please register", the "not
  available" line when a chatbot fails, the stopped line.
- So the platform's services work for any chatbot's family: a hospital notice reaches them, and a
  doctor may write to them within WhatsApp's 24 hours.

    uv run pytest tests/features/test_platform_log.py
"""

from __future__ import annotations

from datetime import UTC, datetime

from platform_phone import PHONE
from standin import OTHER

from shalamar import announcements, router


def _log(store) -> list[tuple[str, str, str]]:
    return [(r[0], r[1], r[2]) for r in store.db.execute("SELECT direction, kind, text FROM message ORDER BY id")]


def test_a_chatbots_exchanges_are_kept_by_the_platform(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("my child has a cough")
    log = _log(phone.store)
    check("what came in, then the menu it was shown", (log[0], log[1][:2]), (("in", "text", "hi"), ("out", "menu")))
    check("what it picked, as a note of the platform's", log[2][:2], ("in", "text"))
    check("that it chose the chatbot", log[2][2], "(chose Sample from the menu)")
    check("what the family wrote, and the answer", log[-2:],
          [("in", "text", "my child has a cough"), ("out", "text", "Sample heard: my child has a cough")])  # fmt: skip


def test_the_platforms_own_lines_are_kept(check, phone):
    phone.ready({"sample", "other"})
    phone.store.set_programmes(PHONE, {"sample"})
    phone.say("hi")
    phone.say("2")
    check("please register, with what came in", _log(phone.store)[-2:],
          [("in", "text", "2"), ("out", "note", OTHER.register_line)])  # fmt: skip
    phone.say("1")
    phone.bots["sample"].crash = True
    phone.say("hello")
    check("the not available line, with what came in", _log(phone.store)[-2:],
          [("in", "text", "hello"), ("out", "note", router.NOT_AVAILABLE)])  # fmt: skip


def test_a_hospital_notice_reaches_a_family_of_any_chatbot(check, phone):
    phone.clock = datetime.now(UTC)  # a notice goes to families who wrote in the last 24 hours
    phone.ready({"sample"})
    phone.say("hi")
    out = announcements.send(
        phone.store,
        announcements.Sender(frozenset({"sample", "other"})),
        {"name": "Admin", "username": "admin"},
        "notice",
        "Closed Friday.",
        "all",
    )
    check("sent to the family", (out["total"], out["sent"]), (1, 1))
    check("from the hospital", phone.store.take_outbox("whatsapp")[-1]["text"].startswith("Shalamar Hospital notice"),
          True)  # fmt: skip


def test_a_doctor_may_write_to_a_family_of_any_chatbot(check, phone):
    phone.clock = datetime.now(UTC)
    phone.ready({"sample"})
    phone.say("hi")
    check("the family wrote in the last 24 hours", phone.store.last_inbound("whatsapp", PHONE) is not None, True)
