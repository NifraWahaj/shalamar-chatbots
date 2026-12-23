"""Each message in the conversation log belongs to the chatbot it was for: what a family tells one
chatbot is never shown to another's staff. Played through the platform alone, with two stand-in
chatbots that say which case a family is on (`case_of`).

    uv run pytest tests/features/test_messages_by_chatbot.py
"""

from __future__ import annotations

import pytest


@pytest.fixture
def two(phone):
    """A family signed up for both stand-ins. `cases` holds the case each has open, if any."""
    cases: dict[str, str] = {}
    for programme, bot in phone.bots.items():
        bot.case_of = lambda patient, p=programme: cases.get(p)
    phone.ready({"sample", "other"})
    return phone, cases


def _texts(store, ref: str) -> list[str]:
    return [m["text"] for m in store.messages(ref)]


def test_one_chatbots_words_never_join_anothers_case(check, two):
    phone, cases = two
    phone.say("hi")
    phone.say("1")
    phone.say("words for sample")  # Sample has no case open yet
    phone.say("menu")
    phone.say("2")
    cases["other"] = "o-1"
    phone.say("words for other")
    kept = _texts(phone.store, "o-1")
    check("its own words are in its case", "words for other" in kept, True)
    check("the other chatbot's are not", "words for sample" in kept, False)
    phone.say("menu")
    phone.say("1")
    cases["sample"] = "s-1"
    phone.say("more for sample")
    kept = _texts(phone.store, "s-1")
    check("they join their own case once it opens", ("words for sample" in kept, "more for sample" in kept),
          (True, True))  # fmt: skip
    check("which has none of the other's", "words for other" in kept, False)
