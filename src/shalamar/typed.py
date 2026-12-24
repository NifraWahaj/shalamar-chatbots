"""Reading what a family typed, where the platform needs it (sign-up, the menu): the message
tidied, and a request to change language or to have the voice notes off or on. The chatbots use the same readers."""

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


def wants_voice(text: str) -> bool | None:
    """ "voice off" or "voice on", written on its own: True for on, False for off, None for
    anything else. Matched on the whole message, like the other written commands, so "turn the
    voice off on the video" inside a sentence is not read as one. Roman Urdu too: a family that
    asked for the messages aloud is the least likely to be writing English."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    if t in {"voice off", "voice stop", "stop voice", "no voice", "awaz band", "awaz band karo", "آواز بند"}:
        return False
    if t in {"voice on", "start voice", "voice please", "awaz on", "awaz chalu", "آواز آن", "آواز چالو"}:
        return True
    return None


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
