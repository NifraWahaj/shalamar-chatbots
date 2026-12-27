"""
What a family may write at any point, or at a step of its own: start again, go back, carry on, "show picture",
thanks, a greeting, "I can't get there". Whole messages, not a word inside one, unless a function says so.
"""

from __future__ import annotations

import re

from shalamar.typed import _tidy
from shalamar_paediatrics.reading.answers import _squash
from shalamar_paediatrics.words import say

_CANT = r"(can ?not|cant|can't|unable to|not able to|no way to|won'?t be able to)"


_REACH = r"(get|come|go|reach|make it|take|bring|travel)"


_CANNOT_ATTEND_RE = re.compile(
    rf"\b{_CANT}\b.*\b{_REACH}\b"
    r"|\bno (transport|transportation|car|ride|money|one to take)\b"
    r"|\btoo far\b"
    # Urdu ("وہاں نہیں پہنچ سکتے", "نہیں آ سکتے") and Roman Urdu ("nahi aa sakte").
    r"|نہیں\s*(پہنچ|آ|لا|لے\s*جا)\s*سک"
    r"|\bnahi?n?\s+(pohanch|pahunch|pohnch|pohonch|aa|a|la|le ja)\s+sak"
)


def _cannot_attend(text: str) -> bool:
    """The family saying they cannot get the child to Shalamar.

    Only consulted once an assessment has finished, so "cannot" here is
    about getting there - it never competes with an answer to a question.
    """
    t = " ".join((text or "").strip().lower().replace("’", "'").split())
    return bool(t) and bool(_CANNOT_ATTEND_RE.search(t))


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


# Their answer to "finish the check under way, or switch to the child whose code they sent?".
_FINISH_WORDS = {"finish", "finish first", "1", "carry on", "continue", "پہلے یہ مکمل کریں", "mukammal"}


_SWITCH_WORDS = {"switch", "switch now", "2", "ابھی بدلیں", "badlein", "badlo"}


RESUME_OPTIONS = (
    {"id": "continue", "label": say("resume.carry_on")},
    {"id": "fresh", "label": say("resume.start_again")},
)


# Their answer to "carry on, or start again?".
_CARRY_ON = {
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
    "جاری رکھیں",
}


_FRESH = {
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
    "دوبارہ شروع کریں",
}


def _resume_choice(text: str) -> str | None:
    """Which of the two they picked, or None if it was neither."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,؟۔")
    return "continue" if t in _CARRY_ON else "fresh" if t in _FRESH else None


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


_RESTART = {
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


def _wants_restart(text: str) -> bool:
    """An explicit request to abandon the current assessment.

    Matched on the whole message, not on a word inside it: "should I stop
    giving her the medicine" is a question about the child, not a request
    to stop the conversation.
    """
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    return t in _RESTART


_CLOSING = {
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


def _is_acknowledgement(text: str) -> bool:
    """A closing word, not a new request."""
    t = " ".join((text or "").strip().lower().split()).strip("!.?,")
    return t in _CLOSING


_GREETINGS = {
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
    return t in _GREETINGS
