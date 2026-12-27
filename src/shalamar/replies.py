"""
What a chatbot built on `Reply` says (src/shalamar/reply_items.py turns it into plug items), and the
per-message language and read-aloud settings (contextvars, so building a reply does not need to know
the sender). The platform's sign-up uses them too.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class Reply:
    """One thing the assistant says. `kind` lets an adapter render it -
    a web bubble, a WhatsApp message, a terminal line."""

    kind: str  # section | instruction | question | note | understood | choice | result | advice
    text: str = ""
    data: dict = field(default_factory=dict)


# The language of the family whose message is being answered: a code of languages/languages.yaml, or None (not asked).
_LANGUAGE: ContextVar[str | None] = ContextVar("language", default=None)
# Whether this family asked for the questions as voice notes (src/shalamar/voice.py). Set per
# message like the language, so building a reply does not need the sender.
_READ_ALOUD: ContextVar[bool] = ContextVar("read_aloud", default=False)
