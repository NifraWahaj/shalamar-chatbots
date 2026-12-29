"""
The symptoms and problems a family names in its own words. Nothing here answers a question: the words can only
open questions, or be quoted back.
"""

from __future__ import annotations

import re
from typing import Any

from shalamar.typed import _tidy, phrase_with, respelt
from shalamar_paediatrics.reading.dataset import in_dataset
from shalamar_paediatrics.rules.engine import Engine


def _mentioned(spec: dict[str, Any], text: str) -> str | None:
    """The word in the parent's messages that names this symptom, if any."""
    low = " " + _tidy(text) + " "
    for word in spec.get("mention_words", []):
        w = str(word).lower()
        if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
            return str(word)
    return None


# Everyday words that mean the message is about the child's health: an opening message with any of these is never treated as off-topic.
_HEALTH_WORDS = re.compile(
    r"(?<![a-z])(sick|ill|unwell|not well|poorly|pain|hurt|ache|vomit|throw|drink|feed|feeding|milk|"
    r"eat|eating|sleep|sleepy|drowsy|fit|seizure|shak|rash|spot|swell|swollen|weak|cry|crying|blood|"
    r"breath|cough|fever|hot|temperature|diarr|loose|stool|motion|ear|eye|cold|nose|chest|tummy|stomach|"
    r"weight|thin|pale|yellow|injur|fell|fall|cut|burn|bite|"
    r"not (?:her|him)self|not (?:ok|okay|right|good|fine)|"
    # Roman Urdu, as parents type it ("bachay ko dast lag gaye hain" must not be taken as off-topic)
    r"bukh[ae]+r|kh[ae]*a*n[sc]i|dast|ult[iy]|ulte|qay|qai|saa?ns|dard|kaa?n|aa?nkh|beemar|bimar|"
    r"peh?t|doodh|daura|jhat?ke|kamzor|khoon|soo?jan|chot|jal ga|jala|khana nahi|pee? nahi|"
    r"tabiyat|tabeeyat|takleef|nazla|zukaam|zukam|"
    # Urdu script
    r"بخار|کھانسی|دست|الٹی|قے|سانس|درد|کان|آنکھ|بیمار|پیٹ|دودھ|دورہ|جھٹک|کمزور|خون|سوج|چوٹ|جل|"
    r"طبیعت|تکلیف|نزلہ|زکام)"
)


# What the chatbot does ask about: a problem named with one of these is not "outside
# the guideline".
_CHECKED_WORDS = re.compile(
    r"(?<![a-z])(vomit|feed|drink|sleep|fit|fits|seizure|convuls|breath|cough|fever|hot|temperature|"
    r"diarr|loose|motion|stool|ear|wheez|chest|rash|measles|spots)"
)


# The same, as parents type it in Roman Urdu and Urdu.
_CHECKED_URDU = re.compile(
    r"(?<![a-z])(bukh[ae]+r|kh[ae]*a*n[sc]i|dast|ult[iy]|ulte|qay|qai|saa?ns|kaa?n|daura|jhat?ke|"
    r"nazla|zukaa?m|doodh|pee? nahi|khana nahi|soo?j|zard|peela|peeli|kamzor|dubla|wazan|"
    r"بخار|کھانسی|دست|الٹی|قے|سانس|کان|دورہ|جھٹک|نزلہ|زکام|دودھ|سوج|زرد|پیلا|پیلی|کمزور|وزن)"
)


# Other signs the guideline checks (swelling of both feet, pallor, thinness, feeding), in English.
_CHECKED_MORE = re.compile(r"(?<![a-z])(swell|swollen|pale|thin|weight|eat|eating|food|tummy|stomach)")


def _read(engine: Engine, text: str) -> str:
    """The parent's words tidied, everyday misspellings put right (rulebook `spellings`)."""
    return _tidy(respelt(text, engine.rules.get("spellings") or {}))


def about_health(engine: Engine, text: str) -> bool:
    """Whether a message says anything about the child's health: a symptom, an everyday health word, a
    problem outside the guideline, or a phrase of the Maaboli dataset - Bimal (reading/dataset.py)."""
    return bool(
        said_symptoms(engine, text)
        or _HEALTH_WORDS.search(_read(engine, text))
        or other_problem(engine, text)
        or in_dataset(text)
    )


def names_a_checked_symptom(engine: Engine, text: str) -> bool:
    """Whether the parent's words name anything the guideline asks about, in English, Roman
    Urdu or Urdu. When nothing is, the chatbot first asks whether the child swallowed something
    harmful or was hurt (rulebook `harm_check`)."""
    low = _read(engine, text)
    return bool(
        said_symptoms(engine, text)
        or _CHECKED_WORDS.search(low)
        or _CHECKED_MORE.search(low)
        or _CHECKED_URDU.search(low)
    )


_DENY_BEFORE = {"no", "not", "without", "never", "dont", "doesnt", "isnt", "hasnt", "didnt"}


_BREAK = {"but", "and", "though"}


_DENY_AFTER = {"nope"}


def said_symptoms(engine: Engine, text: str) -> dict[str, str]:
    """The main symptoms (the areas' opening questions) the parent named in
    their words and did not deny: {sign: the word they used}. "no cough",
    and "not coughing" do not count."""
    gates = [
        m["gated_by"]
        for m in engine.modules
        if m.get("gated_by") and engine.signs.get(m["gated_by"], {}).get("asked") is not False
    ]
    return _mentioned_in(engine, text, gates)


def opened_by_words(engine: Engine, text: str) -> dict[str, str]:
    """The never-asked signs (measles, travel) the parent's words mention and do not
    deny: {sign: the word they used}. Each opens the questions that depend on it."""
    names = [n for n, s in engine.signs.items() if s.get("asked") is False and s.get("mention_words")]
    return _mentioned_in(engine, text, names)


def _mentioned_in(engine: Engine, text: str, names: list[str]) -> dict[str, str]:
    words = _read(engine, text).split()
    areas = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    symptoms = {str(w).lower() for a in areas for w in engine.signs.get(a, {}).get("mention_words", [])}
    found: dict[str, str] = {}
    for sign in names:
        terms = engine.signs.get(sign, {}).get("mention_words") or []
        said = next((str(term) for term in terms if _said(words, str(term).lower().split(), symptoms)), None)
        if said:
            found.setdefault(sign, said)
    return found


def _said(words: list[str], term: list[str], symptoms: set[str]) -> bool:
    """Whether this term is among the words and not denied. The first place it is found decides."""
    for i in range(len(words) - len(term) + 1):
        if words[i : i + len(term)] != term and not (len(term) == 1 and words[i].rstrip("s?") == term[0]):
            continue
        before = words[max(0, i - 3) : i]
        # "no cough but fever": a "no" ends at "but", or at another symptom.
        ends = [j + 1 for j, w in enumerate(before) if w in _BREAK or w.rstrip("s") in symptoms]
        denied = set(before[max(ends, default=0) :]) & _DENY_BEFORE
        return not (denied or set(words[i + len(term) : i + len(term) + 2]) & _DENY_AFTER)
    return False


def other_problem(engine: Engine, text: str) -> str | None:
    """The parent's words for a problem the guideline does not cover, or None (the word list)."""
    block = engine.rules.get("out_of_scope") or {}
    if not text.strip():
        return None
    return phrase_with(text, block.get("words", []), limit=block.get("max_quote", 80))
