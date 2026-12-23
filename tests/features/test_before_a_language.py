"""Before a family has chosen a language, every message goes in English and then Urdu (Nifra,
23 Dec 2026), for any chatbot and the platform's own lines: Urdu only once all of it is agreed,
else English alone. Once they choose, only their language.

    uv run pytest tests/features/test_before_a_language.py
"""

from __future__ import annotations

from platform_phone import PHONE

from shalamar import router, signup, urdu
from shalamar.items import Item

AGREED = signup.WORDS["codes"]["wrong_one"]  # its Urdu is agreed


def _sent(phone, items) -> list[str]:
    start = len(phone.got)
    phone.router._items(PHONE, "sample", items)
    return [b["text"]["body"] for b in phone.got[start:] if b["type"] == "text"]


def test_english_then_urdu_before_a_language(check, phone):
    phone.register({"sample"})
    in_urdu = urdu.say(AGREED, "ur")
    check("the Urdu is agreed", in_urdu != AGREED, True)
    check("English, then Urdu, in one message", _sent(phone, [Item("text", AGREED)]), [f"{AGREED}\n{in_urdu}"])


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
