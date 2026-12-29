"""Every recording a family can hear says exactly the agreed words: the line itself, or for a line
that changes per family its agreed spoken version ("your child" for the name), never a template
with its slots. And every line of the platform and the paediatric chatbot that is read aloud has
its recording, in each language it can be read in.

Checks each language folder's audio/index.yaml (`<line id>: <the words it says>`, written by
tools/make_audio.py --every-message) against the catalogues of lines (src/shalamar/lines.py,
voice.to_record).

    uv run pytest tests/features/test_recordings_say_the_agreed_words.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

from shalamar import lines, voice

ROOT = Path(__file__).resolve().parents[4]
FOLDERS = [ROOT / "languages", ROOT / "bots" / "paediatrics" / "languages"]


def _index() -> dict[tuple[Path, str], dict[str, str]]:
    return {
        (folder, language): yaml.safe_load((folder / language / "audio" / "index.yaml").read_text(encoding="utf-8"))
        for folder in FOLDERS for language in ("en", "ur", "pa")
        if (folder / language / "audio" / "index.yaml").is_file()
    }  # fmt: skip


def test_no_recording_says_a_slot(check):
    slots = [(said, words) for said in _index().values() for words in said.values() if "{" in words or "}" in words]
    check("no recording's words have { or }", slots, [])


def test_each_recording_says_the_agreed_words(check):
    wrong = []
    for (folder, language), said in _index().items():
        current = {line_id: now for home, line_id, _, now in voice.to_record(language, [folder])}
        wrong += [(str(folder.relative_to(ROOT)), language, line_id) for line_id in said if not current.get(line_id)]
    check("every recording says its line's words now (and no retired line is listed)", wrong, [])


def test_every_line_read_aloud_is_recorded(check):
    allowed = yaml.safe_load((ROOT / "languages" / "allowed-gaps.yaml").read_text(encoding="utf-8")) or []
    waiting = {(gap["english"], gap["missing"]) for gap in allowed}
    missing = [
        (str(folder.relative_to(ROOT)), language, line_id)
        for language in ("en", "ur") for folder, line_id, _, now in voice.to_record(language, FOLDERS)
        if not now and (lines.catalogue(folder)[line_id]["en"], f"voice-{language}") not in waiting
    ]  # fmt: skip
    check("each line, in each language it is read aloud in", missing, [])


def test_every_listed_recording_is_there(check):
    gone = [
        (str(folder.relative_to(ROOT)), line_id) for (folder, language), said in _index().items() for line_id in said
        if not (folder / language / "audio" / f"{line_id}.ogg").is_file()
    ]  # fmt: skip
    check("no listed file is missing", gone, [])
