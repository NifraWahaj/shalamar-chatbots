"""Language coverage: every line agreed and recorded in every language."""

from shalamar import readiness

TWO = ["en", "ur"]


def _catalogue(tmp_path, entries: str):
    (tmp_path / "languages").mkdir()
    (tmp_path / "languages" / "allowed-gaps.yaml").write_text("[]\n", encoding="utf-8")
    (tmp_path / "languages" / "lines.yaml").write_text(entries, encoding="utf-8")


def test_unagreed_line_and_accepted_gap(tmp_path, monkeypatch):
    _catalogue(tmp_path, 'a.line: {en: "A sample line.", ur: "ایک جملہ۔", aloud: false}\n')
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    monkeypatch.setattr(readiness.plug, "declared", lambda _: [])
    monkeypatch.setattr(readiness.languages, "codes", lambda: TWO)
    monkeypatch.setattr(readiness.languages, "others", lambda: TWO[1:])
    assert readiness.gaps([]) == [readiness.Gap("platform", "A sample line.", "ur")]
    allowed = tmp_path / "languages" / "allowed-gaps.yaml"
    allowed.write_text(
        "- owner: platform\n  english: A sample line.\n  missing: ur\n  reason: Accepted for this test.\n",
        encoding="utf-8",
    )
    assert readiness.gaps([]) == []


def test_a_line_read_aloud_needs_its_recording_in_each_language(tmp_path, monkeypatch):
    _catalogue(tmp_path, 'a.line: {en: "Medicine time.", ur: "دوا کا وقت۔", agreed: [ur]}\n')
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    monkeypatch.setattr(readiness.plug, "declared", lambda _: [])
    monkeypatch.setattr(readiness.languages, "codes", lambda: TWO)
    monkeypatch.setattr(readiness.languages, "others", lambda: TWO[1:])
    assert readiness.gaps([]) == [
        readiness.Gap("platform", "Medicine time.", "voice-en"),
        readiness.Gap("platform", "Medicine time.", "voice-ur"),
    ]
