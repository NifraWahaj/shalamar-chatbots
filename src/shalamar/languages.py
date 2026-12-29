"""The languages families can choose (languages/languages.yaml), and where each one's words and
recordings are.

One folder per language, in the platform (`languages/<code>/`) and in each chatbot (the folder its
description names as `languages`), each with, where it has any:

- `emergencies.yaml`: the emergency words every chatbot shares, the platform's folder only
  (src/shalamar/emergencies.py);
- `audio/<key>.ogg`: the recordings, in one voice, and `audio/index.yaml`, which line each `line.*`
  recording reads (src/shalamar/voice.py).

Each owner's lines, in every language, are in one catalogue beside those folders
(`<home>/lines.yaml`, src/shalamar/lines.py).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

BASE = "en"  # every line is written in it first, and goes out in it where nothing else is agreed


@cache
def _listed() -> dict[str, dict[str, Any]]:
    from shalamar.paths import ROOT

    listed = yaml.safe_load((ROOT / "languages" / "languages.yaml").read_text(encoding="utf-8")) or {}
    if BASE not in listed:
        raise ValueError(f"languages/languages.yaml must list {BASE}")
    return listed


def codes() -> list[str]:
    """Every language a family can choose, in the order they are offered: English first."""
    return [BASE, *(code for code in _listed() if code != BASE)]


def others() -> list[str]:
    """Every language but English: the ones a line must be agreed in."""
    return codes()[1:]


def about(code: str | None) -> dict[str, Any]:
    """What languages/languages.yaml says of this language (English's, for none or one not listed)."""
    return _listed().get(code or BASE) or _listed()[BASE]


def known(code: str | None) -> bool:
    return code in _listed()


def shows_drafts(code: str | None) -> bool:
    """Whether its words are said before they are agreed (`show_drafts`)."""
    return bool(about(code).get("show_drafts"))


def chain(code: str) -> list[str]:
    """The languages a line is looked for in for a family who chose this one, English apart: its own,
    then its `fallback` ("pa" -> ["pa", "ur"])."""
    after = about(code).get("fallback")
    return [code, str(after)] if after and after != code and known(after) else [code]


def right_to_left(code: str | None) -> bool:
    return bool(about(code).get("right_to_left"))


def name(code: str | None) -> str:
    """Its name in English: "Urdu"."""
    return str(about(code)["name"])


def homes() -> list[Path]:
    """Each owner's `languages` folder, in order: the platform's own, then each chatbot's. Each holds
    that owner's catalogue of lines (`lines.yaml`, src/shalamar/lines.py)."""
    from shalamar import programmes
    from shalamar.paths import ROOT

    return [ROOT / "languages", *(d.languages for d in programmes.declared() if d.languages)]


def folders(language: str) -> list[Path]:
    """This language's folders, in order: the platform's own, then each chatbot's."""
    return [home / language for home in homes()]
