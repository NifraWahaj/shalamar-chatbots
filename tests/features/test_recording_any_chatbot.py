"""The recording tool lists any chatbot's lines, not only the platform's and the Paediatrics
(tools/family_lines.py), each for its owner's own languages folder.

    uv run pytest tests/features/test_recording_any_chatbot.py
"""

from __future__ import annotations

import sys
from dataclasses import replace

import pytest
from standin import SAMPLE

from shalamar import plug
from shalamar.paths import ROOT

sys.path.insert(0, str(ROOT / "tools"))
pytest.importorskip("shalamar_paediatrics")
import family_lines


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
