"""Reading what a family typed, where the platform needs it (sign-up, the menu): the message
tidied, and a request to change language or to have the voice notes off or on. The chatbots use the same readers."""

from __future__ import annotations

import re
import unicodedata

from shalamar import languages


def _digits(text: str) -> str:
    """Any script's digits as 0-9 ("۳" -> "3")."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in text)


def _words(kind: str) -> set[str]:
    """What a family types for this (`switch`, `voice_on`, `voice_off`) in any language."""
    return {str(w).lower() for code in languages.codes() for w in languages.about(code).get(kind) or []}


def _tidy(text: str) -> str:
    """Lower-case, apostrophes and end punctuation dropped, spaces collapsed:
    "No, she's fine!!" -> "no shes fine". Question marks inside stay, so a
    lone "?" still means not sure."""
    t = (text or "").strip().lower().replace("\u2019", "'")
    t = _digits(t)
    if t == "?":
        return t
    t = re.sub(r"[.,!۔،]+", " ", t).replace("'", "")
    return " ".join(t.split()).strip("?؟ ") or t.strip()


def wants_voice(text: str) -> bool | None:
    """ "voice off" or "voice on", written on its own: True for on, False for off, None for
    anything else. Matched on the whole message, like the other written commands, so "turn the
    voice off on the video" inside a sentence is not read as one. Roman Urdu too: a family that
    asked for the messages aloud is the least likely to be writing English. Each language's words
    are in languages/languages.yaml (`voice_on`, `voice_off`), and work for every family."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    if t in _words("voice_off"):
        return False
    if t in _words("voice_on"):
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
    for code in languages.codes():
        if t in {str(w).lower() for w in languages.about(code).get("switch") or []}:
            return code
    return None
