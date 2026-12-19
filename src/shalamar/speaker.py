"""
Working out who is actually typing.

The assistant should recognise when someone other than a parent is
writing. There is a wrinkle worth stating
plainly - this guideline covers children from 2 to 59 months, and a child
that age is not sending WhatsApp messages. So in practice a first-person
account of symptoms means one of:

  * an adult describing their own illness, which is the wrong service
  * an older child using it for themselves, which is outside the guideline
  * a parent writing loosely ("I have a fever at home") - rare, but real

All three need the same thing: ask, rather than assume. Guessing wrong is
expensive in both directions. Treating a parent as the patient throws away
an assessment they need; treating a patient as a parent runs an assessment
built on the wrong body, and asks them to count their own breathing while
they are unwell.

Detection is deliberately conservative. A mention of a child anywhere wins,
because "my daughter says her throat hurts" is a parent speaking.
"""

from __future__ import annotations

import re

# Anyone the message could be about other than the sender. If one of these
# appears, the sender is reporting on someone else and there is nothing to
# clarify.
CHILD_WORDS = (
    "child",
    "children",
    "baby",
    "babies",
    "infant",
    "newborn",
    "toddler",
    "son",
    "daughter",
    "kid",
    "kids",
    "boy",
    "girl",
    "grandson",
    "granddaughter",
    "nephew",
    "niece",
    "brother",
    "sister",
)

# First-person illness. "I have", "my throat".
FIRST_PERSON = (
    r"\bi (?:have|feel|am|'m|got|been)\b",
    r"\bi'?ve\b",
    r"\bmy (?:throat|head|chest|stomach|tummy|ear|nose|body|temperature)\b",
)

_CHILD_RE = re.compile(r"\b(" + "|".join(CHILD_WORDS) + r")\b", re.I)
_FIRST_RE = [re.compile(p, re.I) for p in FIRST_PERSON]


def mentions_a_child(text: str) -> bool:
    return bool(_CHILD_RE.search(text or ""))


def sounds_first_person(text: str) -> bool:
    return any(p.search(text or "") for p in _FIRST_RE)


def needs_clarifying(text: str) -> bool:
    """True when the sender may be describing themselves rather than a child.

    A child referent anywhere overrides, so the common case - a parent
    describing their child - never triggers a question.
    """
    if not text or not text.strip():
        return False
    if mentions_a_child(text):
        return False
    return sounds_first_person(text)


# What the sender said they are, once asked.
PARENT = "parent"
SELF = "self"

# Phrases anywhere in the reply that mean the sender is the patient.
_SELF_PHRASES = (
    "about me",
    "for me",
    "it is me",
    "it's me",
    "its me",
    "myself",
    "my own",
    "i am the",
    "i'm the",
    "im the",
    "mujhe",
    "mere liye",
    "apne liye",
    "apna",
    "khud",
)


def read_answer(text: str) -> str | None:
    """Interpret a reply to 'is this about you, or about a child?'

    Forgiving on purpose. The reply may be a tapped button label, the
    option number WhatsApp sends for a tapped button, or free text, and a
    worried person is not going to phrase it carefully.
    """
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    if not t:
        return None

    # A child mentioned anywhere settles it, so "a child" and "my son" both
    # land here before any self-phrase can match.
    if mentions_a_child(t):
        return PARENT

    if any(phrase in t for phrase in _SELF_PHRASES):
        return SELF
    if t in {"me", "i am", "im", "i'm"}:
        return SELF

    # Tapped buttons arrive as their position: option 1 is the child.
    if t == "1":
        return PARENT
    if t == "2":
        return SELF
    return None
