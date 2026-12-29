"""What the conversation log keeps before a number has agreed to a chatbot's consent:
none of the words it types, codes included. Kept: that it wrote, whether a code was
right, a message it cannot open as what it was, its language and its answer to the consent, and
every reply it was sent. Played through the platform alone with the stand-in chatbots.

    uv run pytest tests/features/test_before_consent.py
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from platform_phone import PHONE
from standin import SAMPLE

from shalamar import access as acc
from shalamar import chatlog


def _came_in(store) -> list[str]:
    return [r[0] for r in store.db.execute("SELECT text FROM message WHERE direction='in' ORDER BY id")]


def _went_out(store) -> int:
    return store.db.execute("SELECT COUNT(*) FROM message WHERE direction='out'").fetchone()[0]


def test_before_the_code_nothing_typed_is_kept(check, phone):
    phone.register({"sample"})
    code = phone.code("sample")
    phone.say("hello, my son has a fever")
    phone.say("4444")
    phone.say("111111")
    phone.say("hi")
    phone.say(code)
    check("the log", _came_in(phone.store), [chatlog.BEFORE_CONSENT, chatlog.BEFORE_CONSENT,
          chatlog.CODE_NOT_ACCEPTED, chatlog.BEFORE_CONSENT, chatlog.CODE_ACCEPTED])  # fmt: skip
    check("the code itself is nowhere", any(code in (t or "") for t in _came_in(phone.store)), False)
    check("every reply is kept", _went_out(phone.store) >= 5, True)


def test_a_wrong_code_still_counts_towards_the_lock(check, phone):
    phone.register({"sample"})
    phone.code("sample")
    for _ in range(acc.MAX_CODE_TRIES):
        phone.say("111111")
    check("locked after the tries", "too many" in phone.say("222222")[0].lower(), True)
    check("each kept only as a code not accepted", set(_came_in(phone.store)), {chatlog.CODE_NOT_ACCEPTED})


def test_the_language_and_the_consent_answer_are_kept_nothing_else(check, phone):
    phone.register({"sample"})
    code = phone.code("sample")
    phone.say(code)
    phone.say("what is this")  # at the language question
    phone.say("English")
    phone.say("why?")  # at the voice notes
    phone.say("no")
    phone.say("is it free?")  # at the consent
    phone.say("I agree")
    check("the log", _came_in(phone.store)[1:], [chatlog.BEFORE_CONSENT, "English", chatlog.BEFORE_CONSENT,
          "no", chatlog.BEFORE_CONSENT, "I agree"])  # fmt: skip
    check("and the consent is recorded", phone.store.consent(PHONE, "sample"), "agreed")


def test_declining_is_kept_as_the_answer(check, phone):
    phone.register({"sample"})
    phone.say(phone.code("sample"))
    phone.say("English")
    phone.say("no")
    phone.say(SAMPLE.consent_decline)
    phone.say("why do you need this")
    check("the answer, then nothing typed", _came_in(phone.store)[3:], [SAMPLE.consent_decline,
          chatlog.BEFORE_CONSENT])  # fmt: skip


def test_a_voice_note_before_consent_is_kept_as_what_it_was(check, phone):
    from shalamar import whatsapp

    phone.register({"sample"})
    phone.say(phone.code("sample"))
    whatsapp.handle_message(phone.router, {"from": PHONE, "id": "w-voice", "type": "audio", "audio": {"id": "a1"}})
    check("as a voice note", _came_in(phone.store)[-1], "(sent a voice note)")


def test_an_unregistered_number_is_unchanged(check, phone):
    phone.say("hello")
    check("only that it wrote", _came_in(phone.store), [chatlog.NOT_KEPT])


def test_a_paused_stopped_or_doctors_family_who_has_not_agreed_keeps_no_words(check, phone):
    """While staff have the family, what it writes is kept for them, but only once it has agreed."""
    phone.ready({"sample"})
    phone.say("hi")
    phone.say("1")  # talking to it
    home = phone.store.family_of("whatsapp", PHONE)
    until = (datetime.now(UTC) + timedelta(hours=1)).isoformat(timespec="seconds")
    states = {
        "stopped": (lambda: phone.store.hold(home, "sample", by="desk"), lambda: phone.store.release(home, "sample")),
        "paused": (lambda: phone.store.pause(by="admin", reason="maintenance"), phone.store.end_pause),
        "doctor": (lambda: phone.store.set_doctor("whatsapp", PHONE, "dr", until),
                   lambda: phone.store.finish_doctor("whatsapp", PHONE)),
    }  # fmt: skip
    for state, (start, end) in states.items():
        for answer in ("declined", "withdrawn", "agreed"):
            phone.store.set_consent(PHONE, "sample", answer)
            start()
            phone.say(f"private words {state} {answer}")
            end()
            kept = f"private words {state} {answer}" in _came_in(phone.store)
            check(f"{state}, {answer}: the words are kept", kept, answer == "agreed")
