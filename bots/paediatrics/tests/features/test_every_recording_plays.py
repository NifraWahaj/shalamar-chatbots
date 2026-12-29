"""Every recorded line plays its own recording, in both languages, sent through the real path: the
words as a family in that language receives them (the chatbot's translation, then the router),
read aloud by the platform (router._aloud, voice.for_text). Counts what was expected against what
was sent, so a note that never plays is found (review E1, 23 Dec 2026).

    uv run pytest tests/features/test_every_recording_plays.py
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from helpers import app_conversation, router_for

from shalamar import lines, translation, voice, whatsapp
from shalamar.items import Item

ROOT = Path(__file__).resolve().parents[4]
FOLDERS = [ROOT / "languages", ROOT / "bots" / "paediatrics" / "languages"]
PHONE = "923000007777"
# What fills each slot, as a chatbot would fill it.
SAMPLE = {
    "name": "Sara", "new": "Ali", "current": "Sara", "names": "Sara and Ali", "quote": "my child has a rash",
    "medicine": "Amoxicillin syrup 250 mg / 5 ml: 5 ml, 3 times a day", "days": "5", "n": "2", "day": "2",
    "end": "28 Dec", "start": "23 Dec", "time": "8:00 am", "times": "8:00 am and 8:00 pm", "next": "9 months",
    "due": "6 weeks", "language": "English",
}  # fmt: skip


def _recorded() -> list[tuple[str, str, Path]]:
    """Each line with a recording (voice.to_record): its language, its English as sent, and the file."""
    out = []
    for language in ("en", "ur"):
        for home, line_id, _, current in voice.to_record(language, FOLDERS):
            if current and line_id != "description.welcome":  # played with the language question (signup.py)
                out.append(
                    (language, lines.catalogue(home)[line_id]["en"], home / language / "audio" / f"{line_id}.ogg")
                )
    return out


def _filled(english: str, language: str) -> str:
    values = dict(SAMPLE, language="اردو" if language == "ur" else "English")
    text = re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], "Sara"), english)
    return translation.right_to_left(translation.say(text, "ur")) if language == "ur" else text


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    """For each recorded line, the recordings the family got with it."""
    mp = pytest.MonkeyPatch()
    conv = app_conversation(tmp_path_factory.mktemp("rec") / "t.db")
    mp.setattr(whatsapp, "send", lambda to, body, store=None: True)
    router = router_for(conv)
    router._upload = lambda path: "id"
    got: list[list[Path]] = []
    real = voice.for_text
    mp.setattr(voice, "for_text", lambda words, language: got.append(real(words, language)) or got[-1])
    out = {}
    for language in ("en", "ur"):
        router.store.set_family_language(PHONE, language)
        for lang, english, path in _recorded():
            if lang != language:
                continue
            got.clear()
            router._items(PHONE, "paediatrics", [Item("text", _filled(english, language))])
            out[(language, english)] = (path, [p for parts in got for p in parts])
    mp.undo()
    return out


@pytest.mark.parametrize("language", ["en", "ur"])
def test_each_recorded_line_plays_its_own_recording(check, played, language):
    mine = {k: v for k, v in played.items() if k[0] == language}
    # Two lines with the same words ("Please tap Yes or No.") each have a recording: either one reads them.
    same = {(lang, english): {p for lg, e, p in _recorded() if (lg, e) == (lang, english)} for lang, english in mine}
    missing = sorted(english for key, (_, heard) in mine.items() if not same[key] & set(heard) for english in [key[1]])
    print(f"{language}: expected {len(mine)}, played {len(mine) - len(missing)}")
    check(f"{language}: every recorded line plays (expected {len(mine)})", missing, [])
