"""Language and recording coverage for the families' fixed messages: in every language of
languages/languages.yaml, each line agreed and each line read aloud recorded as it now reads."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from shalamar import languages, lines, plug, voice
from shalamar.family_lines import keyed
from shalamar.paths import ROOT


@dataclass(frozen=True)
class Gap:
    owner: str
    english: str
    missing: str  # the language whose words are missing ("ur"), or "voice-<language>"


def _finished(codes: list[str]) -> list[str]:
    """The languages that must be complete: not one still shown in draft (`in_progress` counts those)."""
    return [code for code in codes if not languages.shows_drafts(code)]


@dataclass(frozen=True)
class Progress:
    """How far a language shown in draft is, over the platform and its chatbots."""

    language: str
    lines: int
    written: int
    agreed: int
    to_record: int  # its written lines that are read aloud
    recorded: int


def in_progress(homes: list[Path]) -> list[Progress]:
    """Each language shown in draft, in these owners' catalogues."""
    entries = [e for home in homes for e in lines.catalogue(home).values() if not e.get("one_language")]
    out = []
    for language in languages.codes():
        if not languages.shows_drafts(language):
            continue
        aloud = voice.to_record(language, homes)
        out.append(
            Progress(
                language,
                lines=len(entries),
                written=sum(language in e for e in entries),
                agreed=sum(lines.agreed(e, language) is not None for e in entries),
                to_record=len(aloud),
                recorded=sum(current for *_, current in aloud),
            )
        )
    return out


def _catalogue_gaps(owners: dict[str, Path]) -> set[Gap]:
    """In each owner's catalogue (src/shalamar/lines.py): a line not agreed in a language, and a line
    read aloud whose recording is missing or says other words."""
    found: set[Gap] = set()
    for owner, home in owners.items():
        entries = lines.catalogue(home)
        for entry in entries.values():
            for language in _finished(languages.others()):
                if not entry.get("one_language") and lines.agreed(entry, language) is None:
                    found.add(Gap(owner, entry["en"], language))
        for language in _finished(languages.codes()):
            for _, line_id, _, current in voice.to_record(language, [home]):
                if not current:
                    found.add(Gap(owner, entries[line_id]["en"], f"voice-{language}"))
    return found


def gaps(chatbots: str | list[str]) -> list[Gap]:
    """Return the gaps in the selected chatbots and the platform, excluding accepted gaps."""
    modules = plug.listed(chatbots) if isinstance(chatbots, str) else chatbots
    described = tuple(plug.declared(modules))
    owners = {"platform": ROOT / "languages", **{d.programme: d.languages for d in described if d.languages}}
    found = _catalogue_gaps({owner: home for owner, home in owners.items() if lines.catalogue(home)})
    # The shared number's menu, played by its key: once agreed, it must be recorded.
    for language in _finished(languages.others()):
        for entry in keyed(language, described):
            if not voice.recording(entry.key, language):
                found.add(Gap(entry.owner, entry.text, f"voice-{language}"))
    path = ROOT / "languages" / "allowed-gaps.yaml"
    allowed = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    accepted = {Gap(item["owner"], item["english"], item["missing"]) for item in allowed if item["reason"].strip()}
    return sorted(found - accepted, key=lambda gap: (gap.owner, gap.english, gap.missing))
