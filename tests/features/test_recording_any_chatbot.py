"""The recording tool lists the lines of any chatbot without a catalogue of its lines
(src/shalamar/family_lines.py, tools/make_audio.py), each for its owner's own languages folder;
those of the platform and of a chatbot with a catalogue are named by line id (voice.to_record).

    uv run pytest tests/features/test_recording_any_chatbot.py
"""

from __future__ import annotations

import sys
from dataclasses import replace

from standin import SAMPLE

from shalamar import plug, voice
from shalamar.paths import ROOT
from shalamar.router import NOT_AVAILABLE

sys.path.insert(0, str(ROOT / "tools"))
import make_audio
from shalamar import family_lines


def test_its_lines_go_in_its_own_folder(check, tmp_path, monkeypatch):
    for language, name, text in (
        ("ur", "lines.yaml", 'messages: {"Which day suits you?": {text: "x", agreed: false}, "Yes": {text: "y"}}'),
        ("en", "spoken.yaml", '"We noted {quote}.": {text: "We noted your day."}'),
    ):
        (tmp_path / language).mkdir()
        (tmp_path / language / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(plug, "declared", lambda modules: [replace(SAMPLE, languages=tmp_path)])
    mine = {line.english: line.en for line in family_lines.family_lines() if line.owner == "sample"}
    check("its folder", family_lines.homes()["sample"], tmp_path)
    check("its description's", SAMPLE.stopped_line in mine, True)
    check("a line of its own", mine.get("Which day suits you?"), "Which day suits you?")
    check("a changing line as it is spoken", mine.get("We noted {quote}."), "We noted your day.")
    check("a button's lone word is not read", "Yes" in mine, False)


def test_what_it_gives_itself(check, tmp_path, monkeypatch):
    """Its own tools/recordings.py (src/shalamar/chatbot_tools.py)."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "languages").mkdir()
    (tmp_path / "tools" / "recordings.py").write_text(
        "def messages(): return ['Drink water.']\n"
        "def keyed(language): return {'days': 'How many days?'} if language == 'en' else {}\n"
    )
    monkeypatch.setattr(plug, "declared", lambda modules: [replace(SAMPLE, languages=tmp_path / "languages")])
    said = {line.english: line.owner for line in family_lines.family_lines()}
    check("a line of its own", said.get("Drink water."), "sample")
    check("the platform's are not here: they are named by id", NOT_AVAILABLE in said, False)
    check("one played by its key", make_audio.keyed("en"), [make_audio.Keyed("sample", "days", "How many days?")])
    check("in its own folder", make_audio.keyed("en")[0].target("en"),
          tmp_path / "languages" / "en" / "audio" / "days.ogg")  # fmt: skip


def test_with_no_chatbot(check, monkeypatch):
    monkeypatch.setattr(plug, "declared", lambda modules: [])
    check("no lines by their words", family_lines.family_lines(), [])
    check("none played by a key", make_audio.keyed("ur"), [])


def test_a_catalogue_is_recorded_by_id(check, tmp_path):
    (tmp_path / "lines.yaml").write_text(
        'a.said: {en: "Drink water.", ur: "پانی پیئیں۔", agreed: true}\n'
        'a.button: {en: "Yes", ur: "ہاں", agreed: true, aloud: false}\n'
        'a.draft: {en: "Rest.", ur: "آرام کریں۔", agreed: false}\n',
        encoding="utf-8",
    )
    (tmp_path / "en" / "audio").mkdir(parents=True)
    (tmp_path / "en" / "audio" / "a.said.ogg").write_bytes(b"")
    (tmp_path / "en" / "audio" / "index.yaml").write_text("a.said: Drink water.\n", encoding="utf-8")
    check("English", voice.to_record("en", [tmp_path]),
          [(tmp_path, "a.said", "Drink water.", True), (tmp_path, "a.draft", "Rest.", False)])  # fmt: skip
    check("Urdu, only where agreed", voice.to_record("ur", [tmp_path]), [(tmp_path, "a.said", "پانی پیئیں۔", False)])
