"""The lines of a chatbot that keeps no catalogue of its lines, as tools/make_audio.py reads them
aloud for --every-message and src/shalamar/readiness.py checks them.

The platform and any chatbot with a catalogue (`languages/lines.yaml`, src/shalamar/lines.py) are not
here: their recordings are named by line id (voice.to_record). A chatbot without one gives its lines
in its description, its languages/ur/lines.yaml, or its tools/recordings.py
(src/shalamar/chatbot_tools.py). For each, by its English words: whose it is (where its recording
goes), and the words to speak in English and in Urdu.

- A line with a slot ("{name}") is spoken in its agreed spoken version (the owner's
  languages/<code>/spoken.yaml: "your child" in place of the name), or not at all.
- Urdu only where agreed: a line's own agreed Urdu, or its spoken version's.
- Staff-typed words (notices, doctors' messages) are never recorded: they are not here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

import yaml

from shalamar import lines, plug, settings, urdu
from shalamar.chatbot_tools import own
from shalamar.paths import ROOT
from shalamar.router import spoken_menu

SLOT = re.compile(r"\{[a-z_]+\}")


class Line(NamedTuple):
    owner: str  # the chatbot's programme: whose languages folder its recording goes in
    english: str  # the words as the chatbot sends them (what voice.for_text matches)
    en: str  # what is spoken in English
    ur: str | None  # what is spoken in Urdu, if agreed


def catalogued(home: Path | None) -> bool:
    """Whether this owner keeps a catalogue of its lines: nothing here applies to it then."""
    return home is not None and bool(lines.catalogue(home))


def _spoken(home: Path) -> dict[str, dict[str, dict]]:
    """The agreed spoken versions in this folder (languages/), by line, then language."""
    out: dict[str, dict[str, dict]] = {}
    for language in ("en", "ur"):
        path = home / language / "spoken.yaml"
        for line, version in (
            (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
        ).items():
            out.setdefault(line, {})[language] = version
    return out


def _line(owner: str, english: str, spoken: dict) -> Line | None:
    english = english.strip()
    if not SLOT.search(english):
        said = urdu.say(english, "ur")
        return Line(owner, english, english, said if said != english and urdu.all_agreed(english) else None)
    version = spoken.get(english)
    if not version:
        return None  # no agreed spoken version: not read aloud
    ur = version.get("ur") or {}
    return Line(owner, english, version["en"]["text"], ur.get("text") if ur.get("agreed") else None)


def _listed() -> list[plug.Description]:
    return [d for d in plug.declared(plug.listed(settings.get().chatbots)) if d.languages]


def homes() -> dict[str, Path]:
    """Each owner's folder of languages: the platform's, and each listed chatbot's."""
    return {"platform": ROOT / "languages", **{d.programme: d.languages for d in _listed() if d.languages}}


def _described(d: plug.Description) -> list[str]:
    """What a chatbot's description says to families."""
    return [d.menu_line, d.register_line, d.consent, d.consent_agree, d.consent_decline, d.consent_thanks,
            d.consent_declined, d.stopped_line, d.paused_line, d.resumed_line, *(m["text"] for m in d.staff_messages)]  # fmt: skip


def _lines_of(d: plug.Description, home: Path) -> list[str]:
    """A chatbot's lines: its description's, and those it gives itself, or every line with Urdu, agreed or not."""
    more = own(d, "recordings")
    if more and hasattr(more, "messages"):
        return [*_described(d), *more.messages()]
    path = home / "ur" / "lines.yaml"
    words = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
    # A lone word is a button.
    return [*_described(d), *(m for m in words.get("messages") or {} if " " in m.strip())]


def family_lines(described: list[plug.Description] | None = None) -> list[Line]:
    """Every line to read aloud of each chatbot without a catalogue, each once."""
    listed = [d for d in (_listed() if described is None else described) if d.languages and not catalogued(d.languages)]
    out: dict[str, Line] = {}
    for d in listed:
        more = own(d, "recordings")
        for english in more.english_only() if more and hasattr(more, "english_only") else []:
            out[english] = Line(d.programme, english, english, None)
    owners = [(d.programme, _lines_of(d, d.languages), _spoken(d.languages)) for d in listed if d.languages]
    for owner, texts, spoken in owners:
        for text in texts:
            if text and text.strip() not in out and (line := _line(owner, text, spoken)):
                out[line.english] = line
    # A line a chatbot writes in its code, and lists nowhere, is found by its agreed spoken version.
    for owner, _, spoken in owners:
        for english in spoken:
            if english.strip() not in out and (line := _line(owner, english, spoken)):
                out[line.english] = line
    return list(out.values())


class Keyed(NamedTuple):
    """A line whose recording is played by its key (src/shalamar/voice.py, `recording`)."""

    owner: str  # "platform", or the chatbot's programme
    key: str
    text: str

    @property
    def name(self) -> str:
        return f"{self.owner}/{self.key}"


def keyed(language: str = "ur", described: tuple[plug.Description, ...] | None = None) -> list[Keyed]:
    """Every line played by a key rather than a line id: the shared number's spoken menu
    (src/shalamar/router.py, Urdu only, with two chatbots or more), then each chatbot's without a
    catalogue (`keyed` in its tools/recordings.py)."""
    if described is None:
        described = tuple(plug.declared(plug.listed(settings.get().chatbots)))
    out = []
    if language == "ur" and len(described) > 1 and (menu := spoken_menu(described)):
        out.append(Keyed("platform", "voice.menu", menu))
    for d in described:
        if catalogued(d.languages):
            continue
        more = own(d, "recordings")
        if more and hasattr(more, "keyed"):
            out += [Keyed(d.programme, key, text) for key, text in more.keyed(language).items()]
    return out
