"""The reader any chatbot can use for its own list of words (src/shalamar/typed.py, `phrase_with`).

uv run pytest tests/features/test_phrase_with.py
"""

import pytest

from shalamar.typed import phrase_with

WORDS = ["fell", "purple smoke", "گر گیا"]
ASIDE = ["fell asleep"]


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("He FELL off the bed. Now crying", "He FELL off the bed"),
        ("there is purple  smoke", "there is purple smoke"),
        ("بچہ گر گیا", "بچہ گر گیا"),
        ("he felled a tree", None),
        ("purple, then smoke", None),
        ("", None),
        ("she fell  asleep", None),
        ("she fell asleep then fell off the bed", "she fell asleep then fell off the bed"),
    ],
)
def test_the_part_that_holds_a_word(said, found):
    assert phrase_with(said, WORDS, aside=ASIDE) == found


def test_no_words_and_a_long_message(check):
    check("nothing to look for", phrase_with("he fell", []), None)
    long = phrase_with("fell " + "x" * 200, WORDS, limit=20)
    check("cut to the limit", (len(long), long[-1]), (20, "…"))
