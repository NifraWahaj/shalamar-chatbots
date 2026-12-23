"""
Working out who is typing.

    uv run pytest tests/features/test_speaker.py

The guideline covers 2 to 59 months, and a child that age does not send
messages. So a first-person account of symptoms means the sender is
probably describing themselves, which is outside scope - and the safe
response is to ask, not to assess the wrong person.

The important property is the NEGATIVE one: a parent describing their
child must never be interrupted by this question. That is the common case
and a spurious question there is worse than the rare miss.
"""

import pytest

from shalamar_paediatrics.speaker import PARENT, SELF, needs_clarifying, read_answer

# Must NOT trigger - a parent talking about a child
QUIET = [
    "my baby has a fever",
    "my son is coughing",
    "she has diarrhoea",
    "cough for two days",
    "mera beta bimar hai",
    "bachi ko bukhar hai",
    "my daughter says her throat hurts",
    "he won't drink anything",
    "my child has been vomiting",
    "my kid is breathing fast",
]

# SHOULD trigger - sounds like the sender is the patient
ASK = [
    "I have a fever",
    "my throat hurts",
    "I feel hot",
    "I've been vomiting",
    "my head hurts and I feel dizzy",
    "I am unwell",
]

ANSWERS = [
    ("A child", PARENT),
    ("It is about me", SELF),
    ("1", PARENT),
    ("2", SELF),
    ("me", SELF),
    ("my son", PARENT),
    ("myself", SELF),
    ("for a child", PARENT),
    ("banana", None),
]


@pytest.mark.parametrize("text", QUIET)
def test_a_parent_describing_a_child_is_not_interrupted(text):
    assert not needs_clarifying(text)


@pytest.mark.parametrize("text", ASK)
def test_a_first_person_report_is_queried(text):
    assert needs_clarifying(text)


@pytest.mark.parametrize(("text", "expected"), ANSWERS)
def test_the_answer_to_who_is_this_about(text, expected):
    assert read_answer(text) == expected
