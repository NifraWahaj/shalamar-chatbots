"""
What the assistant says: the Reply every channel renders, the yes/no/not-sure
buttons, and the per-message language and read-aloud settings (contextvars, so
building a reply does not need to know the sender).

Pulled out of conversation.py; it re-exports these names.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field

from shalamar import urdu, voice


@dataclass
class Reply:
    """One thing the assistant says. `kind` lets an adapter render it -
    a web bubble, a WhatsApp message, a terminal line."""

    kind: str  # section | instruction | question | note | understood | choice | result | advice
    text: str = ""
    data: dict = field(default_factory=dict)


# The language of the family whose message is being answered: "en", "ur", or None (not asked).
_LANGUAGE: ContextVar[str | None] = ContextVar("language", default=None)
# Whether this family asked for the questions as voice notes (src/shalamar/voice.py). Set per
# message like the language, so building a reply does not need the sender.
_READ_ALOUD: ContextVar[bool] = ContextVar("read_aloud", default=False)

# Ids are the plain words, not positions. A button pressed long after the
# question has moved on then reads as an answer to the wrong question rather
# than as a position in some other list - WhatsApp leaves old buttons
# tappable forever, and "3" means nothing once the list is gone.
BOOL_OPTIONS = (
    {"id": "yes", "label": "Yes"},
    {"id": "no", "label": "No"},
    {"id": "not sure", "label": "Not sure"},
)


def _bool_options(spec: dict) -> list[dict]:
    """Yes, No and Not sure; Yes and No alone where the rulebook says `unsure_button: false`.
    In Urdu for a family who chose it."""
    shown = [o for o in BOOL_OPTIONS if spec.get("unsure_button", True) or o["id"] != "not sure"]
    return [urdu.button(o, _LANGUAGE.get()) for o in shown]


def _aloud(data: dict, key: str) -> None:
    """Put this line's recording on a reply, where the family asked to be read to and we have
    one. Silently does nothing otherwise: the words always stand on their own."""
    if not _READ_ALOUD.get():
        return
    sound = voice.recording(key, _LANGUAGE.get())
    if sound:
        data["audio"] = sound


def _picture(spec: dict) -> str | None:
    """The visual aid for a question: its IMNCI clip if it has one, else the picture always
    shown with it, or the one offered."""
    return spec.get("video") or spec.get("image") or spec.get("picture")
