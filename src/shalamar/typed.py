"""Reading what a family typed, where the platform needs it (sign-up, the menu): the message
tidied, and a request to change language or to have the voice notes off or on. The chatbots use the same readers."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import cache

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


@cache
def _whole_words(phrases: tuple[str, ...]) -> re.Pattern[str]:
    """Any of these words or phrases, whole, as one pattern (a chatbot's list can be long)."""
    return re.compile(rf"\b(?:{'|'.join(re.escape(p) for p in phrases)})\b", re.IGNORECASE)


def phrase_with(text: str, words: Iterable[str], *, aside: Iterable[str] = (), limit: int = 80) -> str | None:
    """The part of a message that holds one of these words, as the family wrote it ("fell off the bed"),
    or None. Whole words only, so "cut" is not found in "cute". `aside`: ordinary phrases that only look
    like one, taken out before looking ("fell asleep"); the rest of the message is still read. For any
    chatbot's own list of words, such as what is an emergency only to it."""
    look, skip = tuple(words), tuple(aside)
    if not look:
        return None
    for part in re.split(r"[.!?;\n]+", text):
        phrase = " ".join(part.split())
        rest = _whole_words(skip).sub(" ", phrase) if skip else phrase
        if _whole_words(look).search(rest):
            return phrase if len(phrase) <= limit else phrase[: limit - 1].rstrip() + "…"
    return None


def respelt(text: str, spellings: Mapping[str, Iterable[str]]) -> str:
    """The message with each listed misspelling as the word it stands for (`{fever: [fevr, fevar]}`), so
    that a chatbot's own reader finds it. Whole words only. For reading, never for what is kept or quoted."""
    for word, typed in spellings.items():
        text = _whole_words(tuple(typed)).sub(word, text)
    return text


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
