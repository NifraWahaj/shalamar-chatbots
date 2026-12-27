"""What a family is told, and what staff see, while its chatbot is stopped or paused or a doctor is
talking with them: the platform's for every chatbot, which is not given the message (router._staff_have_it).
And "voice off", which is the platform's too.

    uv run pytest tests/features/test_staff_have_the_family.py
"""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from platform_phone import PHONE, Phone
from standin import SAMPLE

from shalamar import plug
from shalamar.replies import Reply
from shalamar.router import NOT_AVAILABLE, SENT_TO_STAFF
from shalamar.signup import WORDS

LATER = "2099-01-01T00:00:00+00:00"


@pytest.fixture
def phone(tmp_path, monkeypatch):
    p = Phone(tmp_path, monkeypatch, [SAMPLE])
    p.ready({"sample"})
    p.say("a cough")
    p.home = p.store.family_of("whatsapp", PHONE)
    return p


def alerts(phone) -> list[tuple[str, str, str]]:
    rows = phone.store.db.execute("SELECT kind, level, title FROM alert ORDER BY id")
    return [(r["kind"], r["level"], r["title"]) for r in rows]


def a_doctor_writes(phone):
    phone.store.set_doctor("whatsapp", PHONE, "Dr A", LATER)
    phone.store.log_message("whatsapp", PHONE, "out", kind="doctor", text="How is she?", programme="sample")


def test_stopped(check, phone):
    phone.store.hold(phone.home, "sample", by="Dr A")
    check("told each time", phone.say("hello") + phone.say("hello?"), [SAMPLE.stopped_line] * 2)
    check("staff alerted once", alerts(phone), [("stopped_writing", "warn", "A stopped family is still writing")])
    since = phone.store.held(phone.home, "sample")["at"]
    check(
        "noted, to be told when it is back",
        phone.store.record_notice("family", since, "whatsapp", PHONE, "sample"),
        False,
    )


@pytest.mark.parametrize("own", ["", "The sample chatbot is closed today. In an emergency, call 1122."])
def test_paused(check, phone, own):
    phone.router.described["sample"] = replace(SAMPLE, paused_line=own)
    phone.store.pause(by="Admin", reason="maintenance")
    check("its own line, or the platform's", phone.say("hello"), [own or NOT_AVAILABLE])
    check("staff alerted", [k for k, *_ in alerts(phone)], ["paused_writing"])


def test_a_paused_line_must_say_what_to_do_in_an_emergency():
    assert "1122" in (plug.description_problem(replace(SAMPLE, paused_line="Closed today.")) or "")


def test_before_an_update_a_check_can_be_finished_but_not_started_again(check, phone):
    phone.clock = datetime.now(UTC)
    phone.bots["sample"].starts_again = lambda patient, text: text == "again"
    phone.say("she is hot")
    phone.store.pause(by="Admin", reason="maintenance", finishing=True)
    check("carries on", phone.say("a fever")[0].startswith("Sample heard"), True)
    check("not started again", phone.say("again"), [NOT_AVAILABLE])


def test_a_doctors_chat(check, phone):
    a_doctor_writes(phone)
    check("the first message is confirmed", phone.say("better"), [SENT_TO_STAFF])
    check("the next is not", phone.say("she ate"), [])
    check("the doctor is alerted once", alerts(phone), [("doctor_reply", "info", "The family replied to Dr A")])
    a_doctor_writes(phone)
    check("confirmed again after the doctor writes", phone.say("yes"), [SENT_TO_STAFF])
    said = phone.store.db.execute("SELECT text FROM message WHERE direction='in' ORDER BY id DESC LIMIT 3").fetchall()
    check("all kept", [r["text"] for r in said], ["yes", "she ate", "better"])


def test_the_chatbots_own_emergency_words_during_a_doctors_chat(check, phone):
    phone.bots["sample"].emergency = lambda channel, number, text: (
        [Reply("note", "Go now. Call 1122.")] if "purple" in text else None
    )
    a_doctor_writes(phone)
    check("answered", phone.say("she is purple"), ["Go now. Call 1122."])
    check("other words are the doctor's", phone.say("she is fine"), [])
    rows = phone.store.db.execute("SELECT direction, text FROM message ORDER BY id DESC LIMIT 3").fetchall()
    kept = [(r["direction"], r["text"]) for r in reversed(rows)]
    check("all in the conversation staff see", kept,
          [("in", "she is purple"), ("out", "Go now. Call 1122."), ("in", "she is fine")])  # fmt: skip


def test_an_emergency_hook_that_fails_leaves_the_message_to_the_doctor(check, phone):
    def broken(channel, number, text):
        raise RuntimeError("down")

    phone.bots["sample"].emergency = broken
    a_doctor_writes(phone)
    check("the doctor has it", phone.say("she is purple"), [SENT_TO_STAFF])


def test_voice_off_and_on(check, phone):
    lines = WORDS["read_aloud"]
    check("off", phone.say("Voice off!"), [lines["turned_off"]])
    check("kept", phone.store.family_read_aloud(PHONE), False)
    check("on, in Urdu", phone.say("آواز آن")[-1], lines["turned_on"])
    check("kept", phone.store.family_read_aloud(PHONE), True)
    check("not inside a sentence", phone.say("her voice is off")[-1], "Sample heard: her voice is off")
    phone.store.hold(phone.home, "sample", by="Dr A")
    check("not while it is stopped", phone.say("voice off"), [SAMPLE.stopped_line])
