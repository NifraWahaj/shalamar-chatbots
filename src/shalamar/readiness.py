"""Language and recording coverage for the families' fixed messages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import yaml

from shalamar import plug, voice
from shalamar.family_lines import family_lines, keyed
from shalamar.paths import ROOT

Missing = Literal["urdu", "voice-en", "voice-ur"]


@dataclass(frozen=True)
class Gap:
    owner: str
    english: str
    missing: Missing


def gaps(chatbots: str | list[str]) -> list[Gap]:
    """Return the gaps in the selected chatbots and the platform, excluding accepted gaps."""
    modules = plug.listed(chatbots) if isinstance(chatbots, str) else chatbots
    described = plug.declared(modules)
    found: set[Gap] = set()
    for line in family_lines(described):
        if line.en and not voice.for_text(line.en, "en"):
            found.add(Gap(line.owner, line.english, "voice-en"))
        if line.ur is None:
            found.add(Gap(line.owner, line.english, "urdu"))
        elif not voice.for_text(line.ur, "ur"):
            found.add(Gap(line.owner, line.english, "voice-ur"))

    urdu_keys = {(line.owner, line.key) for line in keyed("ur", tuple(described))}
    for entry in keyed("en", tuple(described)):
        if (entry.owner, entry.key) not in urdu_keys:
            found.add(Gap(entry.owner, entry.text, "urdu"))
        elif not voice.recording(entry.key, "ur"):
            found.add(Gap(entry.owner, entry.text, "voice-ur"))
        if not voice.recording(entry.key, "en"):
            found.add(Gap(entry.owner, entry.text, "voice-en"))

    path = ROOT / "languages" / "allowed-gaps.yaml"
    allowed = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    accepted = {Gap(item["owner"], item["english"], item["missing"]) for item in allowed if item["reason"].strip()}
    return sorted(found - accepted, key=lambda gap: (gap.owner, gap.english, gap.missing))
