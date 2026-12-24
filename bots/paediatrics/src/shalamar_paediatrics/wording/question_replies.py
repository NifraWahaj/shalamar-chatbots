"""The paediatric chatbot's question buttons, voice notes and pictures, on a Reply
(src/shalamar/replies.py)."""

from __future__ import annotations

from typing import Any

from shalamar import urdu, voice
from shalamar.replies import _LANGUAGE, _READ_ALOUD

# Ids are the plain words, not positions. A button pressed long after the
# question has moved on then reads as an answer to the wrong question rather
# than as a position in some other list - WhatsApp leaves old buttons
# tappable forever, and "3" means nothing once the list is gone.
BOOL_OPTIONS = (
    {"id": "yes", "label": "Yes"},
    {"id": "no", "label": "No"},
    {"id": "not sure", "label": "Not sure"},
)


def _bool_options(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Yes, No and Not sure; Yes and No alone where the rulebook says `unsure_button: false`.
    In Urdu for a family who chose it."""
    shown = [o for o in BOOL_OPTIONS if spec.get("unsure_button", True) or o["id"] != "not sure"]
    return [urdu.button(o, _LANGUAGE.get()) for o in shown]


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
