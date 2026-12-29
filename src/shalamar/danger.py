"""Emergencies as families word them ("he had a seizure", "saans ruk gayi"), by patterns: a reader any chatbot
can use for what a fixed phrase cannot cover, with patterns of its own (Paediatrics:
bots/paediatrics/knowledge/danger_patterns.yaml).

The platform's own file, `languages/danger.yaml`, holds only how they are read, for every chatbot. No AI: fixed
groups of words. What is denied ("no fits"), long ago ("a fit last year") or only looks like one ("coughing
fit") is left out. That is never "safe": it only means this reader found nothing.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from shalamar.paths import ROOT

FILE = "danger.yaml"
LIMIT = 80  # characters quoted back
NEAR = 2  # words each side of a match in which a "no" denies it

_PARTS = re.compile(r"[.!?;,\n۔؟،]+|\bbut\b|\blekin\b|\bmagar\b|\bلیکن\b|\bمگر\b", re.IGNORECASE)
_MARKS = re.compile("[\u064b-\u0652\u0670\u0654\u200c\u200d]")  # short vowels, zero-width joiners
# The letters of an Arabic keyboard, as Urdu's.
_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ه": "ہ", "ة": "ہ", "ۀ": "ہ", "أ": "ا", "إ": "ا", "آ": "ا"})


class _Lists(NamedTuple):
    denied: re.Pattern[str]
    not_now: re.Pattern[str]
    not_these: re.Pattern[str]


def plain(text: str) -> str:
    """One spelling for the many ways a word is typed: "Saaans, nahi!" is "sans nahi"."""
    said = _MARKS.sub("", re.sub(r"['’‘`]", "", text.lower()).replace("-", " ")).translate(_LETTERS)
    said = re.sub(r"([a-z])\1+", r"\1", said)  # Latin letters only: Urdu doubles are real (ٹٹی)
    return " ".join(re.sub(r"[^\w\s]", " ", said).split())


def _any_of(words: list[Any]) -> str:
    return "|".join(re.escape(w) for w in sorted({plain(str(w)) for w in words}, key=len, reverse=True))


def _whole(words: list[Any]) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{_any_of(words)})(?!\w)")


def _pattern(template: str, groups: dict[str, str]) -> re.Pattern[str]:
    """ "{breath} .. {not} . {take}": groups and plain words, with up to two words (..) or one (.) between."""
    out = ""
    for piece in template.split():
        if piece in (".", ".."):
            out += rf"(?:\w+ ){{0,{len(piece)}}}"
        elif piece.startswith("{"):
            out += rf"(?:{groups[piece[1:-1]]}) "
        else:
            out += re.escape(plain(piece)) + " "
    return re.compile(rf"(?<!\w){out.rstrip()}(?!\w)")


@cache
def _lists() -> _Lists:
    listed = yaml.safe_load((ROOT / "languages" / FILE).read_text(encoding="utf-8"))
    return _Lists(
        _whole(listed["denied"]),
        _whole(listed["not_now"]),
        _whole(listed["not_these"]),
    )


@cache
def _patterns(path: Path) -> list[tuple[bool, re.Pattern[str]]]:
    """A chatbot's patterns: (it says "not" itself, the pattern)."""
    listed = yaml.safe_load(path.read_text(encoding="utf-8"))
    groups = {name: _any_of(words) for name, words in listed["groups"].items()}
    return [("{not}" in t, _pattern(t, groups)) for templates in listed["danger"].values() for t in templates]


def phrase(text: str, patterns: Path) -> str | None:
    """The part of the message that names an emergency by one of these patterns, as the family wrote it, or
    None."""
    lists, found = _lists(), _patterns(patterns)
    for part in _PARTS.split(text or ""):
        said = " ".join(lists.not_these.sub(" ", plain(part)).split())
        if not said or lists.not_now.search(said):
            continue
        if any(_says(said, pattern, says_not, lists.denied) for says_not, pattern in found):
            quote = " ".join(part.split())
            return quote if len(quote) <= LIMIT else quote[: LIMIT - 1].rstrip() + "…"
    return None


def phrase_of(text: str, phrases: tuple[str, ...]) -> str | None:
    """The part of the message that holds one of a chatbot's own emergency phrases, as the family wrote it,
    or None. Whole words, read as the patterns are: what is denied close by ("no breathing problems"), long
    ago, or an ordinary phrase of `not_these` is left out."""
    lists = _lists()
    wanted = _own(phrases)
    if wanted is None:
        return None
    for part in _PARTS.split(text or ""):
        said = " ".join(lists.not_these.sub(" ", plain(part)).split())
        if said and not lists.not_now.search(said) and _says(said, wanted, False, lists.denied):
            quote = " ".join(part.split())
            return quote if len(quote) <= LIMIT else quote[: LIMIT - 1].rstrip() + "…"
    return None


def still_said(text: str, phrase: str) -> bool:
    """Whether a fixed emergency phrase found in the message is still there once the ordinary phrases of
    `not_these` are set aside: "not breathing" in "he is not breathing fast" is not one."""
    rest = _lists().not_these.sub(" ", plain(text or ""))
    return re.search(rf"(?<!\w){re.escape(plain(phrase))}(?!\w)", rest) is not None


@cache
def _own(phrases: tuple[str, ...]) -> re.Pattern[str] | None:
    return _whole(list(phrases)) if any(plain(str(p)) for p in phrases) else None


def _says(said: str, pattern: re.Pattern[str], says_not: bool, denied: re.Pattern[str]) -> bool:
    """Whether the pattern is there and not denied close by; one that says "not" itself ("not waking")
    cannot be."""
    for hit in pattern.finditer(said):
        near = [*said[: hit.start()].split()[-NEAR:], *hit.group().split(), *said[hit.end() :].split()[:NEAR]]
        if says_not or not denied.search(" ".join(near)):
            return True
    return False
