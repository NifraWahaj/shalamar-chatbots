"""Every recording a family can hear says exactly the agreed words: the line itself, or for a line
that changes per family its agreed spoken version ("your child" for the name), never a template
with its slots. And every family line has its recording, in each language it can be read in.

Checks the recordings index (each media folder's audio/lines.yaml, written by
tools/make_audio.py --every-message) against tools/family_lines.py.

    uv run pytest tests/features/test_recordings_say_the_agreed_words.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tools"))
from family_lines import family_lines

FOLDERS = {"platform": ROOT / "media" / "audio", "paediatrics": ROOT / "bots" / "paediatrics" / "media" / "audio"}


def _index() -> dict[tuple[str, str], dict[str, dict]]:
    out = {}
    for owner, folder in FOLDERS.items():
        listed = yaml.safe_load((folder / "lines.yaml").read_text(encoding="utf-8")) or {}
        for language, entries in listed.items():
            out[(owner, language)] = entries
    return out


def test_no_recording_says_a_slot(check):
    slots = [
        (lang, words, e["says"]) for (_, lang), entries in _index().items() for words, e in entries.items()
        if "{" in e["says"] or "}" in e["says"]
    ]  # fmt: skip
    check("no recording's words have { or }", slots, [])


def test_each_recording_says_the_agreed_words(check):
    lines = {(ln.owner, ln.english): ln for ln in family_lines()}
    wrong = []
    for (owner, language), entries in _index().items():
        for words, e in entries.items():
            ln = lines.get((owner, words))
            agreed = None if ln is None else (ln.ur if language == "ur" else ln.en)
            if e["says"] != agreed:
                wrong.append((owner, language, words, e["says"], agreed))
    check("every recording says its agreed words (and no retired line is listed)", wrong, [])


def test_every_family_line_is_recorded(check):
    index = _index()
    missing = [
        (ln.owner, lang, ln.english) for ln in family_lines() for lang, said in (("en", ln.en), ("ur", ln.ur))
        if said and ln.english not in index.get((ln.owner, lang), {})
    ]  # fmt: skip
    check("each line, in each language it has agreed words in", missing, [])


def test_every_listed_recording_is_there(check):
    gone = [
        (owner, e["file"]) for (owner, _), entries in _index().items() for e in entries.values()
        if not (FOLDERS[owner] / e["file"]).is_file()
    ]  # fmt: skip
    check("no listed file is missing", gone, [])
