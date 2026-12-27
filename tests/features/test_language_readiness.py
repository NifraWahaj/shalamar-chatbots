"""Language coverage and startup reporting."""

from types import SimpleNamespace
from unittest.mock import Mock

from shalamar import language_alert, readiness


def _catalogue(tmp_path, entries: str):
    (tmp_path / "languages").mkdir()
    (tmp_path / "languages" / "allowed-gaps.yaml").write_text("[]\n", encoding="utf-8")
    (tmp_path / "languages" / "lines.yaml").write_text(entries, encoding="utf-8")


def test_unagreed_line_and_accepted_gap(tmp_path, monkeypatch):
    _catalogue(tmp_path, 'a.line: {en: "A sample line.", ur: "ایک جملہ۔", aloud: false}\n')
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    monkeypatch.setattr(readiness.plug, "declared", lambda _: [])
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
    assert readiness.gaps([]) == [
        readiness.Gap("platform", "Medicine time.", "voice-en"),
        readiness.Gap("platform", "Medicine time.", "voice-ur"),
    ]


def test_startup_reports_once_for_all_gaps(monkeypatch):
    gaps = [
        readiness.Gap("example", "A sample line.", "ur"),
        readiness.Gap("platform", "Another line.", "voice-en"),
        readiness.Gap("example", "A sample line.", "voice-en"),
    ]
    monkeypatch.setattr(readiness, "gaps", lambda _: gaps)
    store = SimpleNamespace(add_alert=Mock())
    language_alert.report(store, ["example.bot"])
    store.add_alert.assert_called_once_with(
        "bot_left_out",
        language_alert.TITLE,
        level="warn",
        detail="example: 2, platform: 1",
        key="language_gaps:example: 2, platform: 1",
        for_role="admin",
        programme="",
    )


def test_no_startup_alert_when_coverage_is_complete(monkeypatch):
    monkeypatch.setattr(readiness, "gaps", lambda _: [])
    store = SimpleNamespace(add_alert=Mock())
    language_alert.report(store, [])
    store.add_alert.assert_not_called()


def test_a_failing_check_never_stops_the_service(monkeypatch):
    def broken(_):
        raise ValueError("unreadable file")

    monkeypatch.setattr(readiness, "gaps", broken)
    store = SimpleNamespace(add_alert=Mock())
    language_alert.report(store, [])
    store.add_alert.assert_not_called()
