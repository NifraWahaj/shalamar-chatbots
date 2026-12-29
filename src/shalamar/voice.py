"""The questions read aloud, for a parent who cannot read (media/README.md).

Every question, instruction and button is a fixed sentence - not one of them carries a child's
name - so the audio is made once and shipped as files: nothing is
spoken at run time, no account is needed, no service is called while a family is waiting, and
nothing about a child ever leaves this machine.

The recordings live in each language's folders, as `audio/<key>.ogg` (src/shalamar/languages.py),
one female voice per language.

A missing file is not an error. `recording` returns None and the question goes out as text, the
same way a missing picture costs a parent nothing.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

import yaml

from shalamar import languages, lines


def voice() -> str:
    """The voice in use."""
    return "female"


def folder(language: str | None) -> str:
    return f"{language}-{voice()}"


@cache
def _have(language: str) -> frozenset[str]:
    """Which keys have a recording in this language, the platform's and each chatbot's, read once."""
    return frozenset(p.stem for where in languages.folders(language) for p in (where / "audio").glob("*.ogg"))


def spoken(language: str | None) -> bool:
    """Whether the questions can be read aloud at all in this language, in the voice in use.

    A language with no recordings is never offered them: there would be nothing to send.
    """
    return bool(language) and bool(_have(language))


def recording(key: str, language: str | None) -> str | None:
    """The recording for one line, as a name media.find knows, or None.

    `key` is the line's id in its owner's catalogue (src/shalamar/lines.py), which the file is named
    after (or `voice.menu`, the shared number's menu). A recording of words since changed is never
    played.
    """
    for code in _heard_in(key, language):
        if not spoken(code) or key not in _have(code):
            continue
        one = _by_id(code).get(key)
        if one is not None and not _current(one, code):
            continue
        return f"audio/{folder(code)}/{key}.ogg"
    return None


def _heard_in(key: str, language: str | None) -> list[str]:
    """The languages a line's recording is looked for in: the family's own, and, for a line with no
    words in it, the language those words go out in instead (languages.chain: "pa" -> "ur"). A line
    that has its own words is never read aloud in another language's."""
    if not language:
        return []
    entry = next((e for home in languages.homes() if (e := lines.catalogue(home).get(key))), None)
    if entry is None or entry.get("one_language") or lines.agreed(entry, language) is not None:
        return [language]
    return languages.chain(language)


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
# Every recorded line: each owner's audio/index.yaml in each language, written by tools/make_audio.py
# with the recordings (`<line id>: <the words it says>`), found by the words a family is sent. Words
# with a slot ("{name}") stand for every message made from them, read without the slot's value
# ("your child"), as each line's `voice` was agreed.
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
    text: str | None  # in a language other than English: its agreed words there
    says: str
    entry: dict


def words_for(entry: dict, language: str, entries: dict | None = None) -> str | None:
    """What a catalogue line's voice note says in this language: its `voice` words if it has them,
    else the line itself; in a language other than English only once agreed there. None for a line that is not read aloud in this
    language (its `aloud`, src/shalamar/lines.py), or one with a slot ("{name}") and no spoken version.
    A line with `voice_first` (a question after its instruction) says that line of `entries` first,
    so the two make one voice note."""
    aloud = entry.get("aloud", True)
    if aloud is False or (isinstance(aloud, list) and language not in aloud):
        return None
    said = _said(entry, language)
    if said and entry.get("voice_first"):
        first = _said((entries or {}).get(entry["voice_first"]) or {}, language)
        said = f"{first} {said}" if first else None
    return said


def _said(entry: dict, language: str) -> str | None:
    if not entry:
        return None
    spoken_words = entry.get("voice") or {}
    if entry.get("one_language"):
        # Written in several languages at once (or a language's own name): each voice note says
        # only its own part, and a line with no such part is not read aloud.
        said = spoken_words.get(language)
    elif (words := lines.agreed(entry, language)) is not None:
        said = spoken_words.get(language) or words
    else:
        return None
    return None if not said or _SLOT_WORDS.search(said) else said


_SLOT_WORDS = re.compile(r"\{[a-z_]+\}")


def _catalogued(home: Path, language: str) -> tuple[dict[str, _Recorded], list[tuple[str, _Recorded]]]:
    """An owner's recordings, named by line id, each with the words it says (audio/index.yaml:
    `<id>: <words>`), and the words a family is sent that find it (`[(words, recording)]`)."""
    entries = lines.catalogue(home)
    index = home / language / "audio" / "index.yaml"
    listed = (yaml.safe_load(index.read_text(encoding="utf-8")) or {}) if index.is_file() else {}
    by_id: dict[str, _Recorded] = {}
    found: list[tuple[str, _Recorded]] = []
    for line_id, says in listed.items():
        entry = entries.get(line_id)
        path = home / language / "audio" / f"{line_id}.ogg"
        if entry is None or not path.is_file():
            continue
        text = lines.agreed(entry, language) if language != languages.BASE else None
        one = _Recorded(path, entry["en"], text, says or "", entry)
        by_id[line_id] = one
        if entry.get("one_language"):
            # Sent in several languages at once: found by its own part, a line of the message.
            mine = (entry.get("voice") or {}).get(language)
            found += [(mine, one)] if mine else []
            continue
        found += [(words, one) for words in dict.fromkeys(w for w in (entry["en"], text) if w)]
    return by_id, found


def to_record(language: str, homes: list[Path] | None = None) -> list[tuple[Path, str, str, bool]]:
    """Every catalogue line read aloud in this language, for tools/make_audio.py: the owner's
    folder of languages, the line's id, the words its recording says, and whether the recording
    there now says them (a line reworded since, or never recorded, is not)."""
    out = []
    for home in languages.homes() if homes is None else homes:
        recorded = _catalogued(home, language)[0]
        for line_id, entry in lines.catalogue(home).items():
            words = words_for(entry, language, lines.catalogue(home))
            if words is None:
                continue
            says = spoken_form(words, language)
            one = recorded.get(line_id)
            out.append((home, line_id, says, one is not None and _plain(one.says) == _plain(says)))
    return out


@cache
def _by_id(language: str) -> dict[str, _Recorded]:
    out: dict[str, _Recorded] = {}
    for home in languages.homes():
        out.update(_catalogued(home, language)[0])
    return out


@cache
def _lines(language: str) -> tuple[dict[str, _Recorded], list[tuple[re.Pattern, _Recorded]]]:
    """Every recorded line in this language, found by its English words, and (not English) by the
    words a family in that language is sent: exact words, and words with slots as patterns."""
    exact: dict[str, _Recorded] = {}
    patterns: list[tuple[re.Pattern, _Recorded]] = []
    for home in languages.homes():
        for words, one in _catalogued(home, language)[1]:
            if "{" in words:
                patterns.append((_pattern(words), one))
            else:
                exact.setdefault(_plain(words), one)
    return exact, patterns


def _current(one: _Recorded, language: str) -> bool:
    """Whether a recording still reads what is agreed: never old words aloud."""
    expected = words_for(one.entry, language, lines.catalogue(one.path.parents[2]))
    return expected is not None and _plain(spoken_form(expected, language)) == _plain(one.says)


def _line(words: str, language: str) -> Path | None:
    exact, patterns = _lines(language)
    plain = _plain(words)
    if not plain:
        return None
    one = exact.get(plain) or next((r for pattern, r in patterns if pattern.match(plain)), None)
    return one.path if one is not None and _current(one, language) else None


def _heard(words: str, language: str) -> Path | None:
    """The recording of these words for a family in this language: its own, else that of the language
    a line with no words in it goes out in (languages.chain), found by those words."""
    return next((p for code in languages.chain(language) if spoken(code) and (p := _line(words, code))), None)


def for_text(words: str, language: str | None) -> list[Path]:
    """The recordings that read this message aloud, in order: each paragraph, else each of its
    lines, that has one (a heading or a value with none is left unread, never misread). Empty
    when nothing in it is recorded."""
    if not language or not spoken(language):
        return []
    out: list[Path] = []
    for paragraph in (words or "").split("\n\n"):
        whole = _heard(paragraph, language)
        if whole is not None:
            out.append(whole)
            continue
        for line in paragraph.split("\n"):
            if (p := _heard(line, language)) is not None:
                out.append(p)
            elif heading := _HEADED.match(line):
                # A heading and its words on one line ("*At home:* Keep breastfeeding."): each part.
                out += [p for part in heading.groups() if (p := _heard(part, language)) is not None]
    return out


_HEADED = re.compile(r"^\s*(\*[^*]+\*|[^:*]{1,40}:)\s+(.+)$")


def spoken_form(words: str, language: str) -> str:
    """The words as the voice reads them aloud (tools/make_audio.py), made easy for it to say, by
    what languages/languages.yaml says of the language (`spoken`); the message itself is unchanged.
    A phone number is read digit by digit, with no "dash"; a dash, bracket or colon becomes a pause
    (the voice runs straight on otherwise); °F is said in full; a web address is left out; and words
    the voice gets wrong are spelt the way it says them right (checked against the sounds it makes
    of them, by `PiperVoice.phonemize`)."""
    how = languages.about(language).get("spoken") or {}
    digits = how.get("digits")
    stop, comma = how.get("stop", "."), how.get("comma", ",")
    said = _LINK.sub("", words)  # a web address is for tapping, not for hearing
    if digits:
        said = _PHONE.sub(lambda m: ", ".join(" ".join(digits[int(d)] for d in part) for part in m[0].split("-")), said)
    if how.get("fahrenheit"):
        said = said.replace(" °F", " °F").replace("°F", how["fahrenheit"])
    for wrong, right in how.get("respell") or []:
        said = re.sub(rf"(?<!\w){re.escape(str(wrong))}(?!\w)", str(right), said)
    said = re.sub(r"\s+[—–-]\s+", f"{stop} ", said)  # a dash between words, not in a number
    said = re.sub(r"\s*\(\s*", f"{comma} ", said)
    said = re.sub(r"\s*\)", comma, said)
    said = re.sub(r":(\s)", rf"{stop}\1", said)
    # A pause just made, then the sentence's own mark: the mark alone.
    said = re.sub(rf"[{re.escape(comma + stop)}]\s*([?؟.۔!,،])", r"\1", said)
    return re.sub(r"[ \t]+", " ", said).strip()


_LINK = re.compile(r"\s*https?://\S+")
_PHONE = re.compile(r"(?<![\d-])(?:\d{3}-\d{3}-\d{3}-\d{3}|1122)(?![\d-])")
