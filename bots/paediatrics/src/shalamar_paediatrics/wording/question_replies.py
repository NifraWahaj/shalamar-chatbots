"""The paediatric chatbot's question buttons, voice notes and pictures, on a Reply
(src/shalamar/replies.py)."""

from __future__ import annotations

from typing import Any

from shalamar import translation, voice
from shalamar.replies import _LANGUAGE, _READ_ALOUD
from shalamar_paediatrics.words import say

# Ids are the plain words, not positions. A button pressed long after the
# question has moved on then reads as an answer to the wrong question rather
# than as a position in some other list - WhatsApp leaves old buttons
# tappable forever, and "3" means nothing once the list is gone.
BOOL_OPTIONS = (
    {"id": "yes", "label": say("answer.yes")},
    {"id": "no", "label": say("answer.no")},
    {"id": "not sure", "label": say("answer.not_sure")},
)


def _bool_options(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Yes, No and Not sure; Yes and No alone where the rulebook says `unsure_button: false`.
    In Urdu for a family who chose it."""
    shown = [o for o in BOOL_OPTIONS if spec.get("unsure_button", True) or o["id"] != "not sure"]
    return [translation.button(o, _LANGUAGE.get()) for o in shown]


def _options(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The buttons under a question: a yes/no question's, or "Not measured" under a measurement that
    can be left out (the rulebook's `not_measured`). None under any other number."""
    if spec["type"] == "bool":
        return _bool_options(spec)
    if left_out := spec.get("not_measured"):
        return [translation.button({"id": "not measured", "label": left_out["button"]}, _LANGUAGE.get())]
    return []


def _key(words: str, fallback: str) -> str:
    """The id a line's recording is named after: its catalogue id (src/shalamar/lines.py)."""
    return getattr(words, "id", fallback)


def _aloud(data: dict[str, Any], key: str) -> None:
    """Put this line's recording on a reply, where the family asked to be read to and we have
    one. Silently does nothing otherwise: the words always stand on their own."""
    if not _READ_ALOUD.get():
        return
    sound = voice.recording(key, _LANGUAGE.get())
    if sound:
        data["audio"] = sound


def _picture(spec: dict[str, Any]) -> str | None:
    """The visual aid for a question: its IMNCI clip if it has one, else the picture always
    shown with it, or the one offered."""
    return spec.get("video") or spec.get("image") or spec.get("picture")
