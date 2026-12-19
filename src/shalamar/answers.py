"""
Reading what a family writes: one reply to one question (parse_answer), the
written commands that work at any point ("start again", "voice off", "urdu"),
and the symptom words in their own messages (said_symptoms). Everything here
is pure: text in, meaning out, no store and no state.

Pulled out of conversation.py, where it all lived; conversation.py re-exports
these names, so nothing that imports them from there has to change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from shalamar.ages import _WORD_TO_UNIT, parse_age, parse_duration_days


class _AmbiguousAge:
    """A bare number that could be months or years. Distinct from "did not
    understand": we read it fine, we just will not guess the unit."""


AMBIGUOUS_AGE = _AmbiguousAge()


@dataclass(frozen=True)
class _OutOfRange:
    """A number we read perfectly well, but which the question cannot accept
    (2 breaths a minute, 300 days of cough). Distinct from "no number given":
    telling a parent "I need a number" when they sent one leaves them with
    nothing to try (Nielsen #9), so the reply says what range is expected.

    It carries the number, because which side it fell off matters. Above the
    top it is a slip to ask about again. Below the bottom of a breath count it
    is not a slip at all: see `emergency_below` in the rulebook."""

    value: float | None = None


OUT_OF_RANGE = _OutOfRange()


def _bare_unit(text: str) -> str | None:
    """A reply that is only a unit - "years", "months", "hafte"."""
    word = text.strip().lower().strip("!.?,")
    return _WORD_TO_UNIT.get(word)


_NUMBERED = {"1": "yes", "2": "no", "3": "not sure"}

_NOT_MEASURED = {
    "no",
    "nahi",
    "nahin",
    "نہیں",
    "no thermometer",
    "dont have a thermometer",
    "do not have a thermometer",
    "cant measure",
    "can not measure",
    "cannot measure",
    "not measured",
    "didnt measure",
    "did not measure",
    "no i cant",
    "no cant",
    "unable",
}

_PICTURE_WORDS = {
    "show picture",
    "show the picture",
    "show me the picture",
    "show image",
    "show me the image",
    "picture",
    "image",
    "photo",
    "pic",
    "watch video",
    "watch the video",
    "show video",
    "show me the video",
    "video",
}


def _asked_source(spec: dict) -> str:
    """The confidence key for an answer the caregiver gave directly.

    Mirrors the `reportable` field in the rulebook: `parent` for anything
    they can observe and state, `coached` for anything they had to be
    talked through first.
    """
    return "asked_coached" if spec.get("reportable") == "coached" else "asked_parent"


# The button's id is also a phrase `_cannot_attend` accepts, so a tap and
# the same words typed are one path.
CANNOT_ATTEND = "cannot get there"

_CANT = r"(can ?not|cant|can't|unable to|not able to|no way to|won'?t be able to)"
_REACH = r"(get|come|go|reach|make it|take|bring|travel)"
_CANNOT_ATTEND_RE = re.compile(
    rf"\b{_CANT}\b.*\b{_REACH}\b"
    r"|\bno (transport|transportation|car|ride|money|one to take)\b"
    r"|\btoo far\b"
    # Urdu, as the button reads ("وہاں نہیں پہنچ سکتے") or typed, and Roman Urdu.
    r"|نہیں\s*(پہنچ|آ|لا|لے\s*جا)\s*سک"
    r"|\bnahi?n?\s+(pohanch|pahunch|pohnch|pohonch|aa|a|la|le ja)\s+sak"
)


def _cannot_attend(text: str) -> bool:
    """The family saying they cannot get the child seen.

    Only consulted once an assessment has finished, so "cannot" here is
    about getting there - it never competes with an answer to a question.
    """
    t = " ".join((text or "").strip().lower().replace("’", "'").split())
    return bool(t) and bool(_CANNOT_ATTEND_RE.search(t))


_NEITHER = object()


def _yes_no(text: str):
    """True, False, None for not sure, or _NEITHER if it is none of those.
    Read the same way as every other yes/no answer, so "ya all done" and
    "no not all" work here too."""
    t = _tidy(text)
    if t.startswith(("some", "not all", "a few", "most", "half")):
        return False  # partly vaccinated is behind
    value, understood = parse_answer({"type": "bool", "polarity": "yes"}, text)
    return value if understood else _NEITHER


# Their answer to "finish the check under way, or switch to the child whose code they sent?".
_FINISH_WORDS = {"finish", "finish first", "1", "carry on", "continue", "پہلے یہ مکمل کریں", "mukammal"}
_SWITCH_WORDS = {"switch", "switch now", "2", "ابھی بدلیں", "badlein", "badlo"}

RESUME_OPTIONS = (
    {"id": "continue", "label": "Carry on"},
    {"id": "fresh", "label": "Start again"},
)


def _resume_choice(text: str):
    """Which of the two they picked, or None if it was neither."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    if t in {
        "continue",
        "carry on",
        "carryon",
        "carry",
        "1",
        "yes",
        "resume",
        "same",
        "keep going",
        "go on",
        "jari",
        "jari rakho",
    }:
        return "continue"
    if t in {
        "fresh",
        "start again",
        "start over",
        "restart",
        "new",
        "2",
        "no",
        "start fresh",
        "begin again",
        "dobara",
        "naya",
    }:
        return "fresh"
    return None


_BACK = {
    "go back",
    "back",
    "undo",
    "wrong",
    "wrong answer",
    "mistake",
    "my mistake",
    "i made a mistake",
    "made a mistake",
    "change my answer",
    "change answer",
    "change the answer",
    "previous",
    "previous question",
    "oops",
    "sorry wrong",
    "wait no",
    "thats wrong",
    "that is wrong",
    "i pressed wrong",
    "wrong button",
    "pressed the wrong button",
    "i tapped the wrong one",
    "go back one",
    "wapas",
    "wapis",
    "wapus",
    "waapas",
    "waapis",
    "wapas jao",
    "wapis jao",
    "wapas jayen",
    "wapis jayen",
    "peechay",
    "pichay",
    "واپس",
    "واپس جائیں",
}


def _wants_back(text: str) -> bool:
    """The family asking to change the answer they just gave. Whole message
    only: "she went back to school" is not a request to go back."""
    t = _tidy(text)
    return t in _BACK or _squash(t) in _BACK


def _wants_voice(text: str) -> bool | None:
    """ "voice off" or "voice on", written on its own: True for on, False for off, None for
    anything else. Matched on the whole message, like the other written commands, so "turn the
    voice off on the video" inside a sentence is not read as one. Roman Urdu too: a parent who
    asked for the questions aloud is the least likely to be writing English."""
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


def _wants_restart(text: str) -> bool:
    """An explicit request to abandon the current assessment.

    Matched on the whole message, not on a word inside it: "should I stop
    giving her the medicine" is a question about the child, not a request
    to stop the conversation.
    """
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    return t in {
        "start again",
        "start over",
        "restart",
        "start from the beginning",
        "begin again",
        "reset",
        "cancel",
        "stop",
        "quit",
        "exit",
        "nevermind",
        "never mind",
        "forget it",
        "start a new one",
        "new assessment",
        "different child",
        "another child",
        "dobara",
        "phir se",
        "shuru",
        # Urdu script: going back one answer accepts واپس and voice accepts آواز بند, so an
        # Urdu family writing Urdu can start the check again too.
        "دوبارہ",
        "دوبارہ شروع",
        "دوبارہ شروع کریں",
        "پھر سے",
        "شروع",
        "منسوخ",
    }


def _is_acknowledgement(text: str) -> bool:
    """A closing word, not a new request."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    return t in {
        "ok",
        "okay",
        "k",
        "kk",
        "thanks",
        "thank you",
        "thankyou",
        "ty",
        "got it",
        "understood",
        "alright",
        "right",
        "sure",
        "noted",
        "hmm",
        "👍",
    }


def _is_greeting(text: str) -> bool:
    """Recognise a greeting rather than a failed answer.

    Deliberately loose on salam: it is spelt a dozen ways (assalam, asalaam,
    salam alaikum, aoa) and an exact-match list would correct a parent for
    spelling their own greeting differently.
    """
    t = " ".join(text.strip().lower().replace("-", " ").split()).strip("!.?,")
    if not t or len(t) > 40:
        return False
    if "salam" in t or "salaam" in t or t == "aoa":
        return True
    return t in {
        "hi",
        "hi there",
        "hello",
        "helo",
        "hey",
        "yo",
        "start",
        "help",
        "good morning",
        "good evening",
        "good afternoon",
        "morning",
    }


def _plausible_name(label: str) -> bool:
    """Guard against a stray yes/no landing in the name field. Deliberately
    permissive - any real name passes; only obvious non-answers are refused."""
    t = label.strip().lower()
    if len(t) < 2 or t.isdigit():
        return False
    return t not in {
        "no",
        "yes",
        "n",
        "y",
        "nope",
        "yeah",
        "yep",
        "ok",
        "okay",
        "hi",
        "hello",
        "idk",
        "not sure",
        "dont know",
        "don't know",
        "?",
        "none",
        "n/a",
    }


def _mentioned(spec: dict, text: str) -> str | None:
    """The word in the parent's messages that names this symptom, if any."""
    low = " " + _tidy(text) + " "
    for word in spec.get("mention_words", []):
        w = str(word).lower()
        if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
            return word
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


def names_a_checked_symptom(engine, text: str) -> bool:
    """Whether the parent's words name anything the guideline asks about, in English, Roman
    Urdu or Urdu. When nothing is, the chatbot first asks whether the child swallowed something
    harmful or was hurt (rulebook `harm_check`)."""
    low = _tidy(text)
    return bool(
        said_symptoms(engine, text)
        or _CHECKED_WORDS.search(low)
        or _CHECKED_MORE.search(low)
        or _CHECKED_URDU.search(low)
    )


_DENY_BEFORE = {"no", "not", "without", "never", "dont", "doesnt", "isnt", "hasnt", "didnt"}
_BREAK = {"but", "and", "though"}
_DENY_AFTER = {"nope"}


def said_symptoms(engine, text: str) -> dict:
    """The main symptoms (the areas' opening questions) the parent named in
    their words and did not deny: {sign: the word they used}. "no cough",
    and "not coughing" do not count."""
    gates = [
        m["gated_by"]
        for m in engine.modules
        if m.get("gated_by") and engine.signs.get(m["gated_by"], {}).get("asked") is not False
    ]
    return _mentioned_in(engine, text, gates)


def opened_by_words(engine, text: str) -> dict:
    """The never-asked signs (measles, travel) the parent's words mention and do not
    deny: {sign: the word they used}. Each opens the questions that depend on it."""
    names = [n for n, s in engine.signs.items() if s.get("asked") is False and s.get("mention_words")]
    return _mentioned_in(engine, text, names)


def _mentioned_in(engine, text: str, names: list) -> dict:
    words = _tidy(text).split()
    found: dict = {}
    symptom_words = {
        str(w).lower()
        for m in engine.modules
        if m.get("gated_by")
        for w in engine.signs.get(m["gated_by"], {}).get("mention_words", [])
    }
    for gate in names:
        spec = engine.signs.get(gate, {})
        if gate in found or not spec.get("mention_words"):
            continue
        for term in spec["mention_words"]:
            t = str(term).lower().split()
            for i in range(len(words) - len(t) + 1):
                if words[i : i + len(t)] != t and not (len(t) == 1 and words[i].rstrip("s?") == t[0]):
                    continue
                before = words[max(0, i - 3) : i]
                # "no cough but fever": a "no" ends at "but", or at another symptom.
                cut = max([j + 1 for j, w in enumerate(before) if w in _BREAK or w.rstrip("s") in symptom_words] or [0])
                near_before, near_after = set(before[cut:]), set(words[i + len(t) : i + len(t) + 2])
                if not (near_before & _DENY_BEFORE or near_after & _DENY_AFTER):
                    found[gate] = str(term)
                break
            if gate in found:
                break
    return found


def _answer_word(spec: dict, value) -> str:
    """A recorded value as the parent would have answered the question."""
    if spec.get("type") == "number":
        if value is None:
            return "not sure"
        return f"{value:g} °F" if spec.get("unit") == "temperature" else f"{value:g}"
    if value is None:
        return "not sure"
    said_yes = value if spec.get("polarity", "yes") == "yes" else not value
    return "yes" if said_yes else "no"


def parse_answer(spec: dict, text: str):
    """Interpret a reply to one question. Returns (value, understood)."""
    answer = _tidy(text)

    # Some people would rather type 1 than "yes". Only where the question is
    # yes/no: on a question asking for a count, 2 means two.
    if spec.get("type") == "bool" and answer in _NUMBERED:
        answer = _NUMBERED[answer]

    if answer in _UNSURE or _squash(answer) in _UNSURE:
        return None, True
    # A word that answers this question by itself ("refuse" to "Do they refuse it, or drink only
    # a little?"): listed per question in the rulebook, whole answer only, so a sentence that
    # merely contains the word is not read as an answer.
    if spec.get("type") == "bool":
        if answer in {_tidy(w) for w in spec.get("present_words", [])}:
            return True, True
        if answer in {_tidy(w) for w in spec.get("absent_words", [])}:
            return False, True
    # A count the parent could not make: "not sure couldnt count he kept
    # moving". Only where no number was given at all.
    if (
        spec.get("type") == "number"
        and not re.search(r"\d", answer)
        and re.search(r"not sure|couldnt|could not|cant count|cannot count|dont know|no idea|unable", answer)
    ):
        return None, True

    if spec.get("parser") == "duration" or (
        spec.get("type") == "number" and spec.get("question", "").lower().startswith("how many days")
    ):
        days = parse_duration_days(text)
        if days is None:
            if text.strip().lower() in ("?", "not sure", "dont know", "don't know", "idk", "no idea"):
                return None, True
            return None, False
        lo, hi = spec.get("range", (float("-inf"), float("inf")))
        if not (lo <= days <= hi):
            return _OutOfRange(days), False
        return days, True

    if spec.get("parser") == "age":
        age = parse_age(text)
        if age.months is None:
            return None, False
        if age.ambiguous:
            return AMBIGUOUS_AGE, True
        lo, hi = spec.get("range", (float("-inf"), float("inf")))
        if not (lo <= age.months <= hi):
            return None, False
        return age.months, True

    if spec.get("unit") == "temperature":
        # "no" here means no thermometer: not measured, not "no fever".
        if not re.search(r"\d", answer):
            return (None, True) if re.search(r"\b(no|not|dont|cant|cannot|none)\b", answer) else (None, False)
        raw = text.lower()
        m = re.search(r"(\d{2,3}(?:[.,]\d{1,2})?)", raw)
        if not m:
            return None, False
        value = float(m.group(1).replace(",", "."))
        if value <= 45 or re.search(r"\d\s*°?\s*c\b", raw):
            value = value * 9 / 5 + 32  # a Celsius reading, kept in Fahrenheit like the rest
        value = round(value, 1)
        lo, hi = spec.get("range", (93.2, 110.3))
        return (value, True) if lo <= value <= hi else (_OutOfRange(value), False)

    if spec["type"] == "number":
        digits = ""
        for char in answer:
            if char.isdigit() or (char == "." and digits):
                digits += char
            elif digits:
                break
        if not digits:
            return None, False
        value = float(digits)
        lo, hi = spec.get("range", (float("-inf"), float("inf")))
        if not (lo <= value <= hi):
            return _OutOfRange(value), False
        return value, True

    yes = {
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
    no = {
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
    # A degree of yes: the parent saw it, just not much of it. Doubt
    # ("maybe", "i think so") is a different thing and is read as not sure,
    # above - recording it as a confident yes put words in the parent's mouth.
    hedged = {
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

    for form in (answer, _squash(answer)):
        if form in hedged or form in yes or form in no:
            answer = form
            break

    # "yes she can", "no he doesnt": a yes or no with a short echo of the
    # question. Only the echo - anything longer is not taken as a plain yes or no.
    echo = re.fullmatch(
        r"(yes|ya|yeah|yep|no|nope|nah)\s+(he|she|they|it|we|i)\s+"
        r"(can|cant|cannot|does|doesnt|is|isnt|has|hasnt|did|didnt|do|dont|will|wont)",
        answer,
    )
    if echo and answer not in yes and answer not in no:
        said = "yes" if echo.group(1) in ("yes", "ya", "yeah", "yep") else "no"
        # "yes he can't" says two things. Taken by its first word it once recorded a child who
        # cannot drink as able to: asked again instead.
        negative = echo.group(3) in ("cant", "cannot", "doesnt", "isnt", "hasnt", "didnt", "dont", "wont")
        if (said == "yes") == negative:
            return None, False
        answer = said

    # A general danger sign takes only a clear answer: yes, no, not sure, or a short echo that
    # agrees with itself. "no he is having fits" was once read by its first word as no fits,
    # and the child was sent home. Anything with more words is asked again (and a second
    # unclear reply counts as not sure, conversation.py).
    if spec.get("strict_answer") and answer not in yes and answer not in no and answer not in hedged:
        return None, False

    # "no nothing coming out", "yes all the time": a clear yes or no first,
    # then a few words of colour. Not when the rest qualifies it ("no but
    # sometimes"), and not when it is long - those are not taken as a plain yes or no.
    words = answer.split()
    if (
        answer not in yes
        and answer not in no
        and answer not in hedged
        and 1 < len(words) <= 6
        and not {"but", "except", "sometimes", "maybe", "sure", "not", "lekin", "magar", "shayad", "پر", "لیکن"}
        & set(words[1:])
    ):
        if words[0] in ("yes", "ya", "yeah", "yep", "yup", "haan", "han", "ہاں"):
            answer = "yes"
        elif words[0] in ("no", "nope", "nah", "nahi", "nahin", "نہیں"):
            answer = "no"

    # A hedge means the sign is PRESENT whichever way the question is put.
    # "A little" to "do you hear a harsh sound?" is stridor; "a little" to
    # "is she feeding normally?" is poor feeding. Both are the cautious read.
    if answer in hedged:
        return True, True
    if answer in yes:
        said_yes = True
    elif answer in no:
        said_yes = False
    else:
        return None, False
    return (said_yes if spec.get("polarity", "yes") == "yes" else not said_yes), True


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
    "پتہ نہیں",
    "پتا نہیں",
    "نہیں پتہ",
    "معلوم نہیں",
    "شاید",
    "ہو سکتا ہے",
}

# Urdu and Arabic digits read as 0-9: "۲" is 2, so "2" (No) or a count typed in Urdu.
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


def _squash(text: str) -> str:
    """Repeated letters collapsed, for how people type on a phone:
    "yesss" -> "yes", "noo" -> "no"."""
    return re.sub(r"(.)\1+", r"\1", text)


def _out_of_scope_quote(text: str, words: list[str], limit: int = 80) -> str | None:
    """The parent's own phrase that names a problem outside the guideline ("fell off the bed,
    arm swollen"), or None. Whole words only, so "cut" is not found in "cute"."""
    for part in re.split(r"[.!?;\n]+", text):
        low = part.lower()
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
            phrase = " ".join(part.split())
            return phrase if len(phrase) <= limit else phrase[: limit - 1].rstrip() + "…"
    return None
