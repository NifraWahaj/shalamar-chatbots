"""Answers typed instead of tapped, in English, Roman Urdu and Urdu.

    uv run pytest tests/features/test_typed_answers.py

"haan", "ji", "nahi", "pata nahi", "ہاں", "نہیں", "پتہ نہیں" and the numbers 1, 2, 3 (also in
Urdu digits) are read as Yes, No and Not sure. Anything else gets "Please tap an option".
"""

import pytest
from helpers import born, e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.reading.answers import parse_answer
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
YES_NO = {"type": "bool", "polarity": "yes"}


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("haan", True),
        ("Haan ji!", True),
        ("ji", True),
        ("haan bilkul", True),
        ("ہاں", True),
        ("جی ہاں", True),
        ("1", True),
        ("۱", True),
        ("nahi", False),
        ("Nahiii", False),
        ("ji nahi", False),
        ("nahi woh theek hai", False),
        ("نہیں۔", False),
        ("جی نہیں", False),
        ("2", False),
        ("۲", False),
        ("pata nahi", None),
        ("nahi pata", None),
        ("maloom nahi", None),
        ("shayad", None),
        ("پتہ نہیں", None),
        ("3", None),
    ],
)
def test_read(check, typed, read):
    check(f"{typed!r}", parse_answer(YES_NO, typed), (read, True))


@pytest.mark.parametrize("typed", ["haan lekin kabhi kabhi", "sab theek hai", "pata nahi shayad haan"])
def test_left_unread(check, typed):
    check(f"{typed!r} is not guessed", parse_answer(YES_NO, typed)[1], False)


def test_a_question_answered_in_urdu(check, tmp_path, monkeypatch):
    conv = Conversation(e, SQLiteStore(tmp_path / "t.db"), require_enrolment=False)
    phone = "923000008001"
    conv.store.register_child(conv.store.household_for(CH, phone), "Ali", dob=born(48))
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "ji")
    conv.handle(CH, phone, "he has a cough")
    first = conv.store.get_conversation(CH, phone)["pending"]
    conv.handle(CH, phone, "haan")
    state = conv.store.get_conversation(CH, phone)
    yes_means = e.signs[first].get("polarity", "yes") == "yes"  # "can drink": yes means the sign is absent
    check("haan answers the question", conv.store.facts(state["assessment_id"]).get(first), yes_means)
    out = conv.handle(CH, phone, "kuch samajh nahi aaya")
    check(
        "anything else: tap an option",
        out[0].text,
        "Sorry, I did not follow. Please tap an option: Yes, No or Not sure.",
    )
    check("and the question again", [o["label"] for o in out[-1].data["options"]], ["Yes", "No", "Not sure"])


def test_a_count_in_urdu_digits(check):
    check("۳۰ is 30", parse_answer({"type": "number", "range": [0, 200]}, "۳۰"), (30.0, True))


def test_words_that_answer_a_question(check):
    """A word that answers the question by itself: "refuse" to "Do they refuse it, or drink only
    a little?" means yes; a sentence that only contains the word is not taken."""
    from helpers import e

    from shalamar_paediatrics.reading.answers import parse_answer

    spec = e.signs["not_drinking_or_drinking_poorly"]
    check("refuse: the sign is there", parse_answer(spec, "refuse"), (True, True))
    check("a little: the sign is there", parse_answer(spec, "A little."), (True, True))
    check("drinks well: it is not", parse_answer(spec, "drinks well"), (False, True))
    check("yes still works", parse_answer(spec, "yes"), (True, True))
    check("a sentence is not read as an answer", parse_answer(spec, "she would not refuse a biscuit")[1], False)
