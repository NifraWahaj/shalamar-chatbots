"""The one line played by a key of its own rather than a line id: the shared number's menu, which
lists the chatbots plugged in and so is not in any catalogue. tools/make_audio.py records it, in each
language but English, once all of it is agreed there (src/shalamar/router.py, `spoken_menu`).

Every other line a family hears is in its owner's catalogue and recorded by its id
(src/shalamar/lines.py, voice.to_record).
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from shalamar import languages, plug, settings
from shalamar.paths import ROOT
from shalamar.router import spoken_menu

MENU = "voice.menu"


class Keyed(NamedTuple):
    """A recording played by its key: `voice.recording(key, language)`."""

    owner: str
    key: str
    text: str

    def target(self, language: str) -> Path:
        return ROOT / "languages" / language / "audio" / f"{self.key}.ogg"

    @property
    def name(self) -> str:
        return f"{self.owner}/{self.key}"


def keyed(language: str, described: tuple[plug.Description, ...] | None = None) -> list[Keyed]:
    """The shared number's menu as its voice note in this language says it: with two chatbots or more,
    in a language other than English, once all of it is agreed there. Otherwise nothing."""
    if described is None:
        described = tuple(plug.declared(plug.listed(settings.get().chatbots)))
    if language == languages.BASE or len(described) < 2 or not (menu := spoken_menu(described, language)):
        return []
    return [Keyed("platform", MENU, menu)]
