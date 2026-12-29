"""A language that is not finished (languages/languages.yaml): its drafts are said only where the project
has decided so (`show_drafts`), and a line it does not have is said in its `fallback`, then English.

    uv run pytest tests/features/test_language_fallback.py
"""

import pytest

from shalamar import languages, lines, readiness, translation

LINES = """
a.both: {en: "Both lines.", ur: "Urdu both", pa: "Punjabi both", agreed: [ur]}
a.urdu: {en: "Only the first.", ur: "Urdu only", agreed: [ur]}
a.none: {en: "Neither of them.", ur: "Urdu draft"}
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "lines.yaml").write_text(LINES, encoding="utf-8")
    monkeypatch.setattr(languages, "homes", lambda: [tmp_path])
    translation._words.cache_clear()
    translation._table.cache_clear()
    yield tmp_path
    translation._words.cache_clear()
    translation._table.cache_clear()


@pytest.mark.parametrize(
    ("english", "punjabi", "urdu"),
    [
        ("Both lines.", "Punjabi both", "Urdu both"),
        ("Only the first.", "Urdu only", "Urdu only"),
        ("Neither of them.", "Neither of them.", "Neither of them."),  # Urdu does not show its drafts
    ],
)
def test_its_own_words_then_its_fallback_then_english(home, english, punjabi, urdu):
    assert translation.say(english, "pa") == punjabi
    assert translation.say(english, "ur") == urdu


def test_a_draft_is_shown_but_never_counted_as_agreed(home):
    entry = lines.catalogue(home)["a.both"]
    assert (lines.shown(entry, "pa"), lines.agreed(entry, "pa")) == ("Punjabi both", None)
    (punjabi,) = readiness.in_progress([home])
    assert (punjabi.language, punjabi.lines, punjabi.written, punjabi.agreed) == ("pa", 3, 1, 0)


def test_before_a_language_is_chosen_a_borrowed_line_is_not_said_twice(home):
    assert translation.in_every_language("Both lines.") == "Both lines.\nUrdu both\nPunjabi both"
    assert translation.in_every_language("Both lines.\nOnly the first.") == (
        "Both lines.\nOnly the first.\nUrdu both\nUrdu only"  # all of the Punjabi, or none
    )
