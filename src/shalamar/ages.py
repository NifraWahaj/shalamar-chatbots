"""
Reading a child's age out of what a parent typed.

Age is the most load-bearing number in the whole assessment, so it gets its
own parser rather than sharing the generic numeric one:

  * the fast-breathing threshold is age-banded - 50/min under 12 months,
    40/min from 12 months - so a unit error moves the cut-off by 10 breaths
  * under 2 months the child leaves this guideline entirely and IMCI's
    separate young-infant algorithm applies

Both failure directions are real, and one is dangerous:

  "6 weeks"  read as 6 months  -> a newborn assessed as an infant, and the
                                 young-infant safe default never fires
  "3 years"  read as 3 months  -> threshold rises 40 -> 50, so a genuinely
                                 fast-breathing child reads as normal.
                                 This one hides a pneumonia.

The reverse (months read as years) over-refers, which is survivable. Where
the input is genuinely ambiguous we ask rather than guess in either
direction.
"""

from __future__ import annotations

import re

DAYS_PER_MONTH = 30.4375

MONTHS_PER_UNIT = {
    "day": 1 / DAYS_PER_MONTH,
    "week": 7 / DAYS_PER_MONTH,
    "month": 1.0,
    "year": 12.0,
}

_UNIT_WORDS = {
    "day": ("d", "day", "days"),
    "week": ("w", "wk", "wks", "week", "weeks"),
    "month": ("m", "mo", "mos", "mth", "mths", "month", "months"),
    "year": ("y", "yr", "yrs", "year", "years"),
}

_WORD_TO_UNIT = {w: unit for unit, words in _UNIT_WORDS.items() for w in words}

# A bare number this size or smaller could plausibly be either months or
# years for a child this service covers, so it is not safe to assume.
# Above it, years would put the child out of scope anyway, so months is the
# only sensible reading.
AMBIGUOUS_UP_TO = 5


class Age:
    """Result of reading an age. `months` is None when nothing parsed."""

    def __init__(self, months: float | None, ambiguous: bool = False, unit_given: bool = False):
        self.months = months
        self.ambiguous = ambiguous
        self.unit_given = unit_given

    def __repr__(self) -> str:
        if self.months is None:
            return "Age(unparseable)"
        return (
            f"Age({self.months:.2f} months"
            f"{', ambiguous' if self.ambiguous else ''}"
            f"{', unit given' if self.unit_given else ''})"
        )


def parse_age(text: str) -> Age:
    """Read an age in any unit a parent might reasonably use.

    Handles compound forms ("1 year 6 months"), abbreviations ("18m", "2y"),
    hyphenation ("6-week-old"). Returns months.
    """
    if not text:
        return Age(None)

    cleaned = re.sub(r"[-/]", " ", text.strip().lower())

    # Number, then whatever word follows it. "6 week old" -> (6, "week").
    pairs = re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", cleaned)
    pairs = [(n, w) for n, w in pairs if n]
    if not pairs:
        return Age(None)

    total = 0.0
    saw_unit = False
    for number, word in pairs:
        unit = _WORD_TO_UNIT.get(word)
        if unit:
            total += float(number) * MONTHS_PER_UNIT[unit]
            saw_unit = True

    if saw_unit:
        return Age(round(total, 2), ambiguous=False, unit_given=True)

    # No unit anywhere: a single bare number.
    value = float(pairs[0][0])
    return Age(value, ambiguous=value <= AMBIGUOUS_UP_TO, unit_given=False)


RELATIVE_DAYS = {
    0: ("today", "this morning", "this afternoon", "just now", "just started", "started today", "aaj", "abhi"),
    1: ("yesterday", "since yesterday", "last night", "kal", "raat", "one day", "a day", "1 day"),
    2: ("day before yesterday", "two days", "couple of days", "few days"),
}

_REL = {phrase: days for days, phrases in RELATIVE_DAYS.items() for phrase in phrases}


def parse_duration_days(text: str) -> float | None:
    """Read "how many days" from how a person would actually answer it.

    "Started today" is a normal reply to "how many days has the fever been
    going on". Refusing it and asking for a digit would turn away a parent at
    exactly the moment they are trying to be helpful.
    """
    if not text:
        return None
    t = " ".join(text.strip().lower().replace("-", " ").split()).strip("!.?,")
    if not t:
        return None

    # Urdu digits ("۳ دن") read as the same numbers.
    t = t.translate(_URDU_DIGITS)

    if t in _REL:
        return float(_REL[t])
    # Whole words only: "1 day" was once found inside "21 days", so three weeks of diarrhoea was
    # read as one day.
    # A number said outright wins over a word like "today" ("today it has been 21 days").
    if not re.search(r"\d", t):
        for phrase, days in sorted(_REL.items(), key=lambda kv: -len(kv[0])):
            if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", t):
                return float(days)

    # A range ("1-2 months", "3 or 4 days", "2 se 3 din"): the longer end, the cautious read,
    # since a longer illness is the one a threshold (14 days and more) turns more serious.
    span = re.search(r"(\d+(?:\.\d+)?)\s*(?:to|or|se|ya)?\s+(\d+(?:\.\d+)?)\s*(\w*)", t)
    # "3 days", "about 4 days now", "2 weeks", "2 ہفتے", "1 month"
    m = span or re.search(r"(\d+(?:\.\d+)?)\s*(\w*)", t)
    if m:
        value = float(m.group(2) if span else m.group(1))
        unit = m.group(3) if span else m.group(2)
        if unit in _WEEK_WORDS or (not unit and any(w in t.split() for w in _WEEK_WORDS)):
            value *= 7
        elif unit in _MONTH_WORDS or (not unit and any(w in t.split() for w in _MONTH_WORDS)):
            value *= 30
        return value
    return None


_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_WEEK_WORDS = {"week", "weeks", "wk", "wks", "hafta", "hafte", "haftay", "hafton", "ہفتہ", "ہفتے", "ہفتوں"}
_MONTH_WORDS = {"month", "months", "mahina", "mahine", "mahinay", "mahinon", "مہینہ", "مہینے", "مہینوں"}


def describe(months: float) -> str:
    """Say an age back the way a person would say it."""
    if months < 1:
        return f"{round(months * DAYS_PER_MONTH / 7)} weeks"
    if months < 24:
        return f"{round(months)} months"
    return f"{int(months // 12)} years"
