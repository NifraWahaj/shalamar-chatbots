"""The questions read aloud, for a parent who cannot read (media/README.md).

Every question, instruction and button is a fixed sentence - not one of them carries a child's
name - so the audio is made once and shipped as files: nothing is
spoken at run time, no account is needed, no service is called while a family is waiting, and
nothing about a child ever leaves this machine.

The recordings live in `media/audio/<language>-female/<key>.ogg`, one female voice per
language.

A missing file is not an error. `recording` returns None and the question goes out as text, the
same way a missing picture costs a parent nothing.
"""

from __future__ import annotations

from functools import cache

from shalamar import media


def voice() -> str:
    """The voice in use."""
    return "female"


def folder(language: str | None) -> str:
    return f"{language}-{voice()}"


@cache
def _have(folder_name: str) -> frozenset[str]:
    """Which keys this voice has a recording for in this language, in the platform's media and each
    chatbot's (media.folders), read once."""
    found: set[str] = set()
    for root in media.folders():
        where = root / "audio" / folder_name
        if where.is_dir():
            found |= {p.stem for p in where.glob("*.ogg")}
    return frozenset(found)


def spoken(language: str | None) -> bool:
    """Whether the questions can be read aloud at all in this language, in the voice in use.

    A language with no recordings is never offered them: there would be nothing to send.
    """
    return bool(language) and bool(_have(folder(language)))


def recording(key: str, language: str | None) -> str | None:
    """The recording for one line, as a path under media/ for whatsapp.media_id, or None.

    `key` is the key the file is named after: a sign id for its question,
    "<sign>.instruction" or "<sign>.retry", "button.<id>", "module.<id>".
    """
    if not spoken(language) or key not in _have(folder(language)):
        return None
    return f"audio/{folder(language)}/{key}.ogg"


def reads_aloud(store, phone: str) -> bool:
    """Whether this number gets the questions as voice notes: on unless it wrote "voice off" (no
    choice recorded means on), and only in a language we have recordings for."""
    asked = getattr(store, "family_read_aloud", None)
    chosen = getattr(store, "family_language", None)
    if asked is None or chosen is None:
        return False
    return asked(phone) is not False and spoken(chosen(phone))
