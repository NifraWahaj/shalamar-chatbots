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

import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

import yaml

from shalamar import media, urdu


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


def notes_dir(database: Path | str) -> Path:
    """Where joined voice notes are kept: beside the database, made once per set of recordings. The
    one place the router writes them and the WhatsApp upload accepts them from."""
    return Path(database).parent / "voice-notes"


# ---- any line, for any chatbot ------------------------------------------------------------------
# Every recorded line, by its English words: each media folder's audio/lines.yaml, written by
# tools/make_audio.py with the recordings: per language, {"<words>": {"file": "<lang>-female/<file>.ogg",
# "says": "<what it reads: the agreed spoken version>"}} (a bare file name is read too). Words with
# a slot ("{name}") stand for every message made from them, read without the slot's value ("your
# child"), as Nifra agreed each spoken version.
_SLOT = re.compile(r"\\\{[a-z_]+\\\}")
_DROP = re.compile(r"[*_\u200e\u200f]|[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _plain(words: str) -> str:
    """The words as spoken: no bold, emoji, direction marks or list dash."""
    text = _DROP.sub("", words).strip()
    return " ".join((text[2:] if text.startswith("- ") else text).split())


def _pattern(words: str) -> re.Pattern:
    return re.compile("^" + _SLOT.sub(".+?", re.escape(_plain(words))) + "$")


class _Recorded(NamedTuple):
    path: Path
    english: str  # the line as the chatbot writes it in English, with any slots
    text: str | None  # Urdu: the agreed Urdu text it was recorded against (None in an older index)
    says: str


@cache
def _lines(language: str) -> tuple[dict[str, _Recorded], list[tuple[re.Pattern, _Recorded]]]:
    """Every recorded line in this language, found by its English words, and (not English) by the
    words a family in that language is sent: exact words, and words with slots as patterns."""
    exact: dict[str, _Recorded] = {}
    patterns: list[tuple[re.Pattern, _Recorded]] = []
    for root in media.folders():
        index = root / "audio" / "lines.yaml"
        if not index.is_file():
            continue
        for words, entry in (yaml.safe_load(index.read_text(encoding="utf-8")) or {}).get(language, {}).items():
            if isinstance(entry, str):
                entry = {"file": entry}
            path = root / "audio" / entry["file"]
            if not path.is_file():
                continue
            one = _Recorded(path, words, entry.get("text"), entry.get("says", ""))
            for key in dict.fromkeys(k for k in (words, one.text) if k):
                if "{" in key:
                    patterns.append((_pattern(key), one))
                else:
                    exact.setdefault(_plain(key), one)
    return exact, patterns


def _current(one: _Recorded, language: str) -> bool:
    """Whether a recording still reads what is agreed: never old words aloud."""
    if language == "en":
        return True
    if one.text is not None:
        return urdu.template(one.english, language) == one.text  # reworded since it was recorded
    return one.says == urdu.say(one.english, language)  # an older index: exact lines only


def _line(words: str, language: str) -> Path | None:
    exact, patterns = _lines(language)
    plain = _plain(words)
    if not plain:
        return None
    one = exact.get(plain) or next((r for pattern, r in patterns if pattern.match(plain)), None)
    return one.path if one is not None and _current(one, language) else None


def for_text(words: str, language: str | None) -> list[Path]:
    """The recordings that read this message aloud, in order: each paragraph, else each of its
    lines, that has one (a heading or a value with none is left unread, never misread). Empty
    when nothing in it is recorded."""
    if not language or not spoken(language):
        return []
    out: list[Path] = []
    for paragraph in (words or "").split("\n\n"):
        whole = _line(paragraph, language)
        if whole is not None:
            out.append(whole)
            continue
        for line in paragraph.split("\n"):
            if (p := _line(line, language)) is not None:
                out.append(p)
            elif heading := _HEADED.match(line):
                # A heading and its words on one line ("*At home:* Keep breastfeeding."): each part.
                out += [p for part in heading.groups() if (p := _line(part, language)) is not None]
    return out


_HEADED = re.compile(r"^\s*(\*[^*]+\*|[^:*]{1,40}:)\s+(.+)$")
