"""Every line a family can be sent, as tools/make_audio.py reads them aloud for --every-message:
the platform's own (knowledge/platform.yaml, sign-up and the shared number's lines), and those of each
chatbot listed in CHATBOTS: its description, and the lines of its languages/ur/lines.yaml, or those it gives in
their place (its tools/recordings.py: src/shalamar/chatbot_tools.py). For each, by its English words: whose it is
(where its recording goes), and the words to speak in English and in Urdu.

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

from shalamar import access, plug, router, settings, signup, urdu
from shalamar.chatbot_tools import own
from shalamar.paths import ROOT
from shalamar.router import spoken_menu

PLATFORM = ROOT / "knowledge" / "platform.yaml"
PLATFORM_URDU = ROOT / "languages" / "ur" / "lines.yaml"

SLOT = re.compile(r"\{[a-z_]+\}")


def _both(line: str) -> list[tuple[str, str, str | None]]:
    """A platform line sent in English and Urdu together (before a family has chosen): each part,
    spoken in its own language."""
    english, _, urdu_part = line.partition("\n")
    return [(english, english, None), *([(urdu_part, "", urdu_part)] if urdu_part else [])]


class Line(NamedTuple):
    owner: str  # "platform", or the chatbot's programme: whose languages folder its recording goes in
    english: str  # the words as the chatbot sends them (what voice.for_text matches)
    en: str  # what is spoken in English
    ur: str | None  # what is spoken in Urdu, if agreed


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
    """Every family line to read aloud, the platform's first, each once."""
    listed = _listed() if described is None else described
    words = signup.WORDS
    platform = [*words["not_registered"], *words["codes"].values(), words["language"]["retry"],
                words["language"]["switched"], words["availability"]["resumed_all"], router.NOT_AVAILABLE,
                words["updated"], words["emergency"]["reply"], *words["read_aloud"].values(), router.SENT_TO_STAFF,
                router.MENU, router.BACK, signup.UNREADABLE_MID_CHECK]  # fmt: skip
    out: dict[str, Line] = {}
    for said in (access.SEND_CODE, access.WRONG_CODE, access.TOO_MANY_TRIES):
        if re.search(r"\n[^\n]*[\u0600-\u06ff]", said):  # written in both already
            for words_, en, ur in _both(said):
                out[words_] = Line("platform", words_, en, ur)
        else:
            platform.append(said)  # English only, its Urdu from languages/ur/lines.yaml
    for d in listed:
        more = own(d, "recordings")
        for english in more.english_only() if more and hasattr(more, "english_only") else []:
            out[english] = Line(d.programme, english, english, None)
    owners = [("platform", platform, _spoken(ROOT / "languages")),
              *((d.programme, _lines_of(d, d.languages), _spoken(d.languages)) for d in listed if d.languages)]  # fmt: skip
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


def _platform_keyed(language: str, described: tuple[plug.Description, ...]) -> dict[str, str]:
    """The language question's spoken line, and the shared number's menu (src/shalamar/router.py), shown
    only with two chatbots or more. Urdu only, where agreed: a family who chose English can read them."""
    if language != "ur":
        return {}
    out = {}
    spoken = yaml.safe_load(PLATFORM.read_text(encoding="utf-8"))["language"]["spoken"]
    said = (yaml.safe_load(PLATFORM_URDU.read_text(encoding="utf-8")).get("messages") or {}).get(spoken) or {}
    if said.get("agreed"):
        out["voice.language"] = said["text"]
    if len(described) > 1 and (menu := spoken_menu(described)):
        out["voice.menu"] = menu
    return out


def keyed(language: str = "ur", described: tuple[plug.Description, ...] | None = None) -> list[Keyed]:
    """Every line played by its key, the platform's first."""
    if described is None:
        described = tuple(plug.declared(plug.listed(settings.get().chatbots)))
    out = [Keyed("platform", key, text) for key, text in _platform_keyed(language, described).items()]
    for d in described:
        more = own(d, "recordings")
        if more and hasattr(more, "keyed"):
            out += [Keyed(d.programme, key, text) for key, text in more.keyed(language).items()]
    return out
