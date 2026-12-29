"""
Reading one reply to one question (parse_answer). Everything here is pure: text in, meaning out, no store and
no state. What a family may write at any point is in commands.py, and the symptoms they name in symptoms.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from shalamar.typed import _tidy, _whole_words
from shalamar_paediatrics.reading.ages import parse_age, parse_duration_days

# A question as the rulebook writes it (`signs`).
Spec = dict[str, Any]
# What was read, and whether the reply was understood: (True, True), (None, True) for "not sure", (None, False).
Parsed = tuple[Any, bool]


@dataclass(frozen=True)
class _OutOfRange:
    """A number we read perfectly well, but which the question cannot accept
    (2 breaths a minute, 300 days of cough). Distinct from "no number given":
    telling a parent "I need a number" when they sent one leaves them with
    nothing to try (Nielsen #9), so the reply says what range is expected.

    It carries the number, because which side it fell off matters. Above the
    top it is a slip to ask about again. Below the bottom of a breath count it
    is not a slip at all: see `emergency_below` in the rulebook."""

    value: float


_NUMBERED = {"1": "yes", "2": "no", "3": "not sure"}


_UNSURE = {
    "?",
    "dont know",
    "don't know",
    "idk",
    "not sure",
    "no idea",
    "cant tell",
    "can't tell",
    "dunno",
    "not sur",
    "unsure",
    "i dont know",
    "i don't know",
    "not sure really",
    # Doubt, not a degree of yes.
    "maybe",
    "maybe yes",
    "maybe not",
    "i think so",
    "think so",
    "i think",
    "possibly",
    "perhaps",
    "might be",
    "could be",
    "i guess",
    "shayad",
    "not really sure",
    "not too sure",
    "hard to say",
    "hard to tell",
    # Roman Urdu and Urdu
    "pata nahi",
    "pata nahin",
    "pata nai",
    "pta nahi",
    "pta nai",
    "nahi pata",
    "nahin pata",
    "maloom nahi",
    "malum nahi",
    "nahi maloom",
    "ho sakta hai",
    "ho sakti hai",
    "ho sakte hain",
    "پتہ نہیں",
    "پتا نہیں",
    "نہیں پتہ",
    "معلوم نہیں",
    "شاید",
    "ہو سکتا ہے",
    "ہو سکتی ہے",
    "ہو سکتے ہیں",
}
_UNSURE |= {"پتہ نئیں", "پتا نئیں", "نئیں پتہ", "نہیں پتا", "کی پتہ", "کیہ پتہ", "معلوم نئیں"}  # Punjabi


_YES = {
    "y",
    "yes",
    "yeah",
    "yep",
    "true",
    "ya",
    "yah",
    "yea",
    "yup",
    "ys",
    "ok yes",
    "yes yes",
    "yes he does",
    "yes she does",
    "yes he is",
    "yes she is",
    "yes it is",
    "yes they are",
    "yes they do",
    # Roman Urdu and Urdu
    "haan",
    "han",
    "haa",
    "ha",
    "haanji",
    "haan ji",
    "han ji",
    "ji",
    "jee",
    "ji haan",
    "ji han",
    "g",
    "g haan",
    "bilkul",
    "ہاں",
    "ہاں جی",
    "جی",
    "جی ہاں",
    "بالکل",
}
_YES |= {"aho", "aaho", "aho ji", "آہو", "آہو جی", "ہان"}  # Punjabi


_NO = {
    "n",
    "no",
    "nope",
    "false",
    "none",
    "not at all",
    "nah",
    "nopes",
    "no no",
    "never",
    "not really",
    "no he doesnt",
    "no she doesnt",
    "no he isnt",
    "no she isnt",
    "no its not",
    "no they arent",
    "no they dont",
    "no they are fine",
    "no theyre fine",
    "no shes fine",
    "no hes fine",
    "no she is fine",
    "no he is fine",
    "no its fine",
    "nahi",
    "nahin",
    "nai",
    "nhi",
    "nahee",
    "na",
    "naa",
    "nahi ji",
    "ji nahi",
    "ji nahin",
    "g nahi",
    "bilkul nahi",
    "نہیں",
    "نہیں جی",
    "جی نہیں",
    "نا",
    "بالکل نہیں",
}
_NO |= {"نئیں", "نئیں جی", "جی نئیں", "نئی", "نہی", "نہ"}  # Punjabi


# A degree of yes: the parent saw it, just not much of it. Doubt
# ("maybe", "i think so") is a different thing and is read as not sure,
# above - recording it as a confident yes put words in the parent's mouth.
_HEDGED = {
    "a little",
    "a bit",
    "a little bit",
    "slightly",
    "sometimes",
    "kind of",
    "sort of",
    "somewhat",
    "mild",
    "mildly",
    "occasionally",
    "thora",
    "thora sa",
    "kuch",
    "yes a little",
    "yes a bit",
    "a little yes",
}


# What a hedged yes is read as (_yes_or_no).
_A_LITTLE = "a little"
_COULD_NOT_COUNT = re.compile(r"not sure|couldnt|could not|cant count|cannot count|dont know|no idea|unable")
# "yes she can", "no he doesnt". Only the echo: anything longer is not taken as a plain yes or no.
_ECHO = re.compile(
    r"(yes|ya|yeah|yep|no|nope|nah)\s+(he|she|they|it|we|i)\s+"
    r"(can|cant|cannot|does|doesnt|is|isnt|has|hasnt|did|didnt|do|dont|will|wont)"
)
# Words after a yes or no that qualify it.
_QUALIFIED = {"but", "except", "sometimes", "maybe", "sure", "not", "lekin", "magar", "shayad", "پر", "لیکن"}


def _asked_source(spec: dict[str, Any]) -> str:
    """The confidence key for an answer the caregiver gave directly.

    Mirrors the `reportable` field in the rulebook: `parent` for anything
    they can observe and state, `coached` for anything they had to be
    talked through first.
    """
    return "asked_coached" if spec.get("reportable") == "coached" else "asked_parent"


def _not_measured(spec: Spec, text: str) -> bool:
    """Whether this says the measurement asked for has not been taken, in the rulebook's own words for
    it (`not_measured`): the whole message (`words`), or part of a sentence that gives no reading (`says`)."""
    said = spec.get("not_measured", {})
    if _tidy(text) in {_tidy(w) for w in said.get("words", [])}:
        return True
    parts = [_tidy(p) for p in re.split(r"[.,!?;\n،۔؟]+", text)]
    if not said.get("says") or not any(_whole_words(tuple(said["says"])).search(p) for p in parts):
        return False
    value, understood = parse_answer(spec, text)
    return not understood or value is None


_NEITHER = object()


def _yes_no(text: str) -> Any:
    """True, False, None for not sure, or _NEITHER if it is none of those.
    Read the same way as every other yes/no answer, so "ya all done" and
    "no not all" work here too."""
    t = _tidy(text)
    if t.startswith(("some", "not all", "a few", "most", "half")):
        return False  # partly vaccinated is behind
    value, understood = parse_answer({"type": "bool", "polarity": "yes"}, text)
    return value if understood else _NEITHER


def parse_answer(spec: Spec, text: str) -> Parsed:
    """Interpret a reply to one question. Returns (value, understood)."""
    answer = _tidy(text)
    yes_no = spec.get("type") == "bool"

    # Some people would rather type 1 than "yes". Only where the question is
    # yes/no: on a question asking for a count, 2 means two.
    if yes_no:
        answer = _NUMBERED.get(answer, answer)

    if answer in _UNSURE or _squash(answer) in _UNSURE:
        return None, True
    if yes_no and (own := _own_words(spec, answer)) is not None:
        return own, True
    # A count the parent could not make: "not sure couldnt count he kept
    # moving". Only where no number was given at all.
    if spec.get("type") == "number" and not re.search(r"\d", answer) and _COULD_NOT_COUNT.search(answer):
        return None, True

    if spec.get("parser") == "duration" or (
        spec.get("type") == "number" and spec.get("question", "").lower().startswith("how many days")
    ):
        return _days(spec, text)
    if spec.get("parser") == "age":
        return _age(spec, text)
    if spec.get("unit") == "temperature":
        return _temperature(spec, answer, text)
    if spec["type"] == "number":
        return _number(spec, answer)
    said_yes = _yes_or_no(answer, strict=bool(spec.get("strict_answer")))
    if said_yes is None:
        return None, False
    # A hedge means the sign is PRESENT whichever way the question is put.
    # "A little" to "do you hear a harsh sound?" is stridor; "a little" to
    # "is she feeding normally?" is poor feeding. Both are the cautious read.
    if said_yes == _A_LITTLE or spec.get("polarity", "yes") == "yes":
        return bool(said_yes), True
    return not said_yes, True


def _own_words(spec: Spec, answer: str) -> bool | None:
    """A word that answers this question by itself ("refuse" to "Do they refuse it, or drink only
    a little?"): listed per question in the rulebook, whole answer only, so a sentence that
    merely contains the word is not read as an answer."""
    if answer in {_tidy(w) for w in spec.get("present_words", [])}:
        return True
    if answer in {_tidy(w) for w in spec.get("absent_words", [])}:
        return False
    return None


def _within(spec: Spec, value: float, usual: tuple[float, float] = (float("-inf"), float("inf"))) -> bool:
    lo, hi = spec.get("range", usual)
    return bool(lo <= value <= hi)


def _days(spec: Spec, text: str) -> Parsed:
    days = parse_duration_days(text)
    if days is None:
        return None, text.strip().lower() in ("?", "not sure", "dont know", "don't know", "idk", "no idea")
    return (days, True) if _within(spec, days) else (_OutOfRange(days), False)


def _age(spec: Spec, text: str) -> Parsed:
    age = parse_age(text)
    if age.months is None or age.ambiguous or not _within(spec, age.months):  # a bare "3": months or years
        return None, False
    return age.months, True


def _temperature(spec: Spec, answer: str, text: str) -> Parsed:
    # "no" here means no thermometer: not measured, not "no fever".
    if not re.search(r"\d", answer):
        return None, bool(re.search(r"\b(no|not|dont|cant|cannot|none)\b", answer))
    raw = text.lower()
    m = re.search(r"(\d{2,3}(?:[.,]\d{1,2})?)", raw)
    if not m:
        return None, False
    value = float(m.group(1).replace(",", "."))
    if value <= 45 or re.search(r"\d\s*°?\s*c\b", raw):
        value = value * 9 / 5 + 32  # a Celsius reading, kept in Fahrenheit like the rest
    value = round(value, 1)
    return (value, True) if _within(spec, value, (93.2, 110.3)) else (_OutOfRange(value), False)


def _number(spec: Spec, answer: str) -> Parsed:
    """The first number in the answer."""
    digits = ""
    for char in answer:
        if char.isdigit() or (char == "." and digits):
            digits += char
        elif digits:
            break
    if not digits:
        return None, False
    value = float(digits)
    return (value, True) if _within(spec, value) else (_OutOfRange(value), False)


def _yes_or_no(answer: str, strict: bool) -> bool | str | None:
    """True, False, _A_LITTLE for a hedged yes, or None when it is not clearly one of them."""
    for form in (answer, _squash(answer)):
        if form in _HEDGED:
            return _A_LITTLE
        if form in _YES or form in _NO:
            return form in _YES
    if echo := _ECHO.fullmatch(answer):
        # "yes she can", "no he doesnt": a yes or no with a short echo of the question. "yes he can't"
        # says two things. Taken by its first word it once recorded a child who cannot drink as able to:
        # asked again instead.
        said_yes = echo.group(1) in ("yes", "ya", "yeah", "yep")
        negative = echo.group(3) in ("cant", "cannot", "doesnt", "isnt", "hasnt", "didnt", "dont", "wont")
        return None if said_yes == negative else said_yes
    # A general danger sign takes only a clear answer: yes, no, not sure, or a short echo that
    # agrees with itself. "no he is having fits" was once read by its first word as no fits,
    # and the child was sent home. Anything with more words is asked again (and a second
    # unclear reply counts as not sure, conversation/steps/asking.py).
    return None if strict else _first_word(answer.split())


def _first_word(words: list[str]) -> bool | None:
    """ "no nothing coming out", "yes all the time": a clear yes or no first, then a few words of colour.
    Not when the rest qualifies it ("no but sometimes"), and not when it is long."""
    if not 1 < len(words) <= 6 or _QUALIFIED & set(words[1:]):
        return None
    if words[0] in ("yes", "ya", "yeah", "yep", "yup", "haan", "han", "ہاں"):
        return True
    return False if words[0] in ("no", "nope", "nah", "nahi", "nahin", "نہیں") else None


def _squash(text: str) -> str:
    """Repeated letters collapsed, for how people type on a phone:
    "yesss" -> "yes", "noo" -> "no"."""
    return re.sub(r"(.)\1+", r"\1", text)
