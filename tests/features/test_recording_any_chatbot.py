"""The recording tool lists any chatbot's lines, not only the platform's
(src/shalamar/family_lines.py, tools/make_audio.py), each for its owner's own languages folder.

    uv run pytest tests/features/test_recording_any_chatbot.py
"""

from __future__ import annotations

import sys
from dataclasses import replace

from standin import SAMPLE

from shalamar import plug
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
    check("the platform's stay the platform's", said[NOT_AVAILABLE], "platform")
    check("one played by its key", make_audio.keyed("en"), [make_audio.Keyed("sample", "days", "How many days?")])
    check("in its own folder", make_audio.keyed("en")[0].target("en"),
          tmp_path / "languages" / "en" / "audio" / "days.ogg")  # fmt: skip


def test_with_no_chatbot(check, monkeypatch):
    monkeypatch.setattr(plug, "declared", lambda modules: [])
    check("the platform's lines alone", {line.owner for line in family_lines.family_lines()}, {"platform"})
    check("and its spoken language question", [k.name for k in make_audio.keyed("ur")], ["platform/voice.language"])
