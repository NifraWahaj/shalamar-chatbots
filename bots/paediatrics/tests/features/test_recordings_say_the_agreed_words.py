"""Every recording a family can hear says exactly the agreed words: the line itself, or for a line
that changes per family its agreed spoken version ("your child" for the name), never a template
with its slots. And every family line of the platform and the paediatric chatbot has its recording,
in each language it can be read in. (Another chatbot's lines go as words until they are recorded.)

Checks the recordings index (each language folder's audio/index.yaml, written by
tools/make_audio.py --every-message) against src/shalamar/family_lines.py.

    uv run pytest tests/features/test_recordings_say_the_agreed_words.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tools"))
from shalamar.family_lines import family_lines

FOLDERS = {"platform": ROOT / "languages", "paediatrics": ROOT / "bots" / "paediatrics" / "languages"}


def _index() -> dict[tuple[str, str], dict[str, dict]]:
    out = {}
    for owner, folder in FOLDERS.items():
        for language in ("en", "ur"):
            index = folder / language / "audio" / "index.yaml"
            out[(owner, language)] = yaml.safe_load(index.read_text(encoding="utf-8"))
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
        if ln.owner in FOLDERS and said and ln.english not in index.get((ln.owner, lang), {})
    ]  # fmt: skip
    check("each line, in each language it has agreed words in", missing, [])


def test_every_listed_recording_is_there(check):
    gone = [
        (owner, e["file"]) for (owner, language), entries in _index().items() for e in entries.values()
        if not (FOLDERS[owner] / language / "audio" / e["file"]).is_file()
    ]  # fmt: skip
    check("no listed file is missing", gone, [])
