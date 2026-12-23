"""Reading what a family typed, where the platform needs it (sign-up, the menu): the message
tidied, and a request to change language. The chatbots use the same readers."""

from __future__ import annotations

import re

_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _tidy(text: str) -> str:
    """Lower-case, apostrophes and end punctuation dropped, spaces collapsed:
    "No, she's fine!!" -> "no shes fine". Question marks inside stay, so a
    lone "?" still means not sure."""
    t = (text or "").strip().lower().replace("\u2019", "'").translate(_URDU_DIGITS)
    if t == "?":
        return t
    t = re.sub(r"[.,!۔،]+", " ", t).replace("'", "")
    return " ".join(t.split()).strip("?؟ ") or t.strip()


def _wants_language(text: str) -> str | None:
    """A family asking to be written to in the other language, at any point.

    The language is asked once, right after consent. Without this there would be no way back:
    a number set to Urdu would stay on Urdu, and the only remedy would be to remove the family
    and register them again. Voice has its two words; this is the same idea for the language.

    Matched on the whole message, like the other written commands, so "she only speaks Urdu"
    inside a sentence is not read as a request to switch.
    """
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    if t in {"english", "eng", "angrezi", "english please", "in english", "انگریزی", "انگلش"}:
        return "en"
    if t in {"urdu", "urdu please", "in urdu", "urdu mein", "urdu me", "اردو", "اردو میں"}:
        return "ur"
    return None
