"""Before a family has chosen a language, every message goes in English, then Urdu, then Punjabi,
for any chatbot and the platform's own lines: each only once all of it is agreed in it,
else English alone. Once they choose, only their language.

    uv run pytest tests/features/test_before_a_language.py
"""

from __future__ import annotations

from platform_phone import PHONE

from shalamar import router, signup, translation
from shalamar.items import Item

AGREED = signup.WORDS["codes"]["wrong_one"]  # its Urdu and Punjabi are agreed


def _sent(phone, items) -> list[str]:
    start = len(phone.got)
    phone.router._items(PHONE, "sample", items)
    return [b["text"]["body"] for b in phone.got[start:] if b["type"] == "text"]


def test_english_then_urdu_then_punjabi_before_a_language(check, phone):
    phone.register({"sample"})
    in_urdu, in_punjabi = translation.say(AGREED, "ur"), translation.say(AGREED, "pa")
    check("the Urdu and the Punjabi are agreed", len({AGREED, in_urdu, in_punjabi}), 3)
    want = [f"{AGREED}\n{in_urdu}\n{in_punjabi}"]
    check("English, then Urdu, then Punjabi, in one message", _sent(phone, [Item("text", AGREED)]), want)


def test_english_alone_while_its_urdu_is_not_agreed(check, phone):
    phone.register({"sample"})
    check("English only", _sent(phone, [Item("text", "Sample: first question")]), ["Sample: first question"])


def test_a_line_already_in_both_is_not_doubled(check, phone):
    phone.register({"sample"})
    from shalamar import access

    check("as it is", _sent(phone, [Item("text", access.SEND_CODE)]), [access.SEND_CODE])


def test_once_a_language_is_chosen_only_that_one(check, phone):
    phone.ready({"sample"}, language="en")
    check("English only", _sent(phone, [Item("text", AGREED)]), [AGREED])


def test_the_platforms_own_lines_too(check):
    check("the not available line, before a language", router._say(router.NOT_AVAILABLE, None).count("\n") >= 1, True)
