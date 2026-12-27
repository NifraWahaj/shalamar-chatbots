"""Every line a family hears is recorded by its id in its owner's catalogue (voice.to_record,
tools/make_audio.py), in each owner's own languages folder; the shared number's menu is the one
line played by a key (src/shalamar/family_lines.py).

    uv run pytest tests/features/test_recording_any_chatbot.py
"""

from __future__ import annotations

import sys

from standin import OTHER, SAMPLE

from shalamar import plug, voice
from shalamar.paths import ROOT

sys.path.insert(0, str(ROOT / "tools"))
import make_audio


def test_the_menu_is_played_by_its_key(check, monkeypatch):
    monkeypatch.setattr(plug, "declared", lambda modules: [SAMPLE, OTHER])
    monkeypatch.setattr(make_audio, "_keyed", lambda language: __import__("shalamar.family_lines").family_lines.keyed(
        language, (SAMPLE, OTHER)))  # fmt: skip
    check("only the menu, by its key", {m.key for m in make_audio.keyed("ur")} <= {"voice.menu"}, True)
    check("never in English", make_audio.keyed("en"), [])


def test_with_one_chatbot_no_menu(check, monkeypatch):
    monkeypatch.setattr(plug, "declared", lambda modules: [SAMPLE])
    check("none played by a key", make_audio.keyed("ur"), [])


def test_a_catalogue_is_recorded_by_id(check, tmp_path):
    (tmp_path / "lines.yaml").write_text(
        'a.said: {en: "Drink water.", ur: "پانی پیئیں۔", agreed: [ur]}\n'
        'a.button: {en: "Yes", ur: "ہاں", agreed: [ur], aloud: false}\n'
        'a.draft: {en: "Rest.", ur: "آرام کریں۔"}\n',
        encoding="utf-8",
    )
    (tmp_path / "en" / "audio").mkdir(parents=True)
    (tmp_path / "en" / "audio" / "a.said.ogg").write_bytes(b"")
    (tmp_path / "en" / "audio" / "index.yaml").write_text("a.said: Drink water.\n", encoding="utf-8")
    check("English", voice.to_record("en", [tmp_path]),
          [(tmp_path, "a.said", "Drink water.", True), (tmp_path, "a.draft", "Rest.", False)])  # fmt: skip
    check("Urdu, only where agreed", voice.to_record("ur", [tmp_path]), [(tmp_path, "a.said", "پانی پیئیں۔", False)])
