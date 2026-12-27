"""A number in parts inside Urdu reads left to right, as on an English phone.

After an Urdu letter a phone takes the digits as Arabic numbers, and a hyphen does not join those,
so 042-111-205-205 came out as 205-205-111-042. An invisible left-to-right mark (U+200E) before
the number fixes it; the agreed Urdu wording is unchanged.

uv run pytest tests/features/test_urdu_numbers.py
"""

from shalamar import access as acc
from shalamar import translation

LRM = "\u200e"
SHALAMAR = "042-111-205-205"


def test_the_hospital_number_in_urdu_is_marked(check):
    out = translation.numbers_left_to_right("دوبارہ دیکھیں یا 042-111-205-205 پر کال کریں۔")
    check("marked just before the number", LRM + SHALAMAR in out, True)
    check("marked once, however often it passes through", translation.numbers_left_to_right(out), out)
    check("the words are unchanged", out.replace(LRM, ""), "دوبارہ دیکھیں یا 042-111-205-205 پر کال کریں۔")


def test_english_and_whole_numbers_are_left_alone(check):
    check("an English line", translation.numbers_left_to_right(f"Call {SHALAMAR}"), f"Call {SHALAMAR}")
    check("1122 in Urdu", translation.numbers_left_to_right("1122 پر کال کریں"), "1122 پر کال کریں")
    check("a time in Urdu", translation.numbers_left_to_right("10:30 بجے"), "10:30 بجے")
    check("a range in Urdu is marked", translation.numbers_left_to_right("2-59 ماہ"), LRM + "2-59 ماہ")


def test_every_agreed_urdu_line_with_the_number_goes_out_marked(check):
    lines = [
        u["text"]
        for u in translation._words("ur")["messages"].values()
        if isinstance(u, dict) and u.get("agreed") and SHALAMAR in (u.get("text") or "")
    ]
    check("there are such lines", len(lines) > 0, True)
    for u in lines:
        check("marked", LRM + SHALAMAR in translation.right_to_left(u), True)


def test_the_english_and_urdu_messages_before_a_language_is_chosen(check):
    body = translation.message_numbers({"type": "text", "text": {"body": acc.WRONG_CODE}})
    said = body["text"]["body"]
    english, in_urdu = said.split("\n")
    check("the English line is unchanged", english, acc.WRONG_CODE.split("\n")[0])
    check("the Urdu line is marked", LRM + SHALAMAR in in_urdu, True)
