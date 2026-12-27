"""Language and recording coverage for the families' fixed messages."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from shalamar import lines, plug, voice
from shalamar.family_lines import catalogued, family_lines, keyed
from shalamar.paths import ROOT

Missing = Literal["urdu", "voice-en", "voice-ur"]


@dataclass(frozen=True)
class Gap:
    owner: str
    english: str
    missing: Missing


def _catalogue_gaps(owners: dict[str, Path]) -> set[Gap]:
    """The gaps of each owner that keeps a catalogue of its lines (src/shalamar/lines.py): a line with
    no agreed Urdu, and a line read aloud whose recording is missing or says other words."""
    found: set[Gap] = set()
    for owner, home in owners.items():
        entries = lines.catalogue(home)
        for entry in entries.values():
            if not entry.get("one_language") and not (entry.get("agreed") and entry.get("ur")):
                found.add(Gap(owner, entry["en"], "urdu"))
        for language in ("en", "ur"):
            for _, line_id, _, current in voice.to_record(language, [home]):
                if not current:
                    found.add(Gap(owner, entries[line_id]["en"], f"voice-{language}"))  # type: ignore[arg-type]
    return found


def gaps(chatbots: str | list[str]) -> list[Gap]:
    """Return the gaps in the selected chatbots and the platform, excluding accepted gaps."""
    modules = plug.listed(chatbots) if isinstance(chatbots, str) else chatbots
    described = plug.declared(modules)
    owners = {"platform": ROOT / "languages", **{d.programme: d.languages for d in described if d.languages}}
    found = _catalogue_gaps({owner: home for owner, home in owners.items() if catalogued(home)})
    lines_ = family_lines(described)
    # A line played by its key has its Urdu under that key (checked below), not by its words.
    urdu_keys = {(line.owner, line.key) for line in keyed("ur", tuple(described))}
    paired = {entry.text for entry in keyed("en", tuple(described)) if (entry.owner, entry.key) in urdu_keys}
    for line in lines_:
        # Recordings are found by the words as sent, so a line with a name is matched by its pattern.
        if line.en and not voice.for_text(line.english, "en"):
            found.add(Gap(line.owner, line.english, "voice-en"))
        if line.ur is None:
            if line.english not in paired:
                found.add(Gap(line.owner, line.english, "urdu"))
        elif not voice.for_text(line.english, "ur"):
            found.add(Gap(line.owner, line.english, "voice-ur"))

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
