"""Language coverage and startup reporting."""

from types import SimpleNamespace
from unittest.mock import Mock

from shalamar import language_alert, readiness
from shalamar.family_lines import Line


def test_unagreed_line_and_accepted_gap(tmp_path, monkeypatch):
    (tmp_path / "languages").mkdir()
    allowed = tmp_path / "languages" / "allowed-gaps.yaml"
    allowed.write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    monkeypatch.setattr(readiness.plug, "declared", lambda _: [])
    monkeypatch.setattr(
        readiness, "family_lines", lambda _: [Line("example", "A sample line.", "A sample line.", None)]
    )
    monkeypatch.setattr(readiness, "keyed", lambda *_: [])
    monkeypatch.setattr(readiness.voice, "for_text", lambda *_: ["recording"])
    assert readiness.gaps([]) == [readiness.Gap("example", "A sample line.", "urdu")]
    allowed.write_text(
        "- owner: example\n  english: A sample line.\n  missing: urdu\n  reason: Accepted for this test.\n",
        encoding="utf-8",
    )
    assert readiness.gaps([]) == []


def test_startup_reports_once_for_all_gaps(monkeypatch):
    gaps = [
        readiness.Gap("example", "A sample line.", "urdu"),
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


def test_a_line_with_a_name_is_matched_by_the_words_as_sent(tmp_path, monkeypatch):
    (tmp_path / "languages").mkdir()
    (tmp_path / "languages" / "allowed-gaps.yaml").write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr(readiness, "ROOT", tmp_path)
    monkeypatch.setattr(readiness.plug, "declared", lambda _: [])
    sent = "Medicine time for {name}."
    monkeypatch.setattr(readiness, "family_lines", lambda _: [Line("example", sent, "Medicine time.", "دوا کا وقت۔")])
    monkeypatch.setattr(readiness, "keyed", lambda *_: [])
    monkeypatch.setattr(readiness.voice, "for_text", lambda words, _: ["recording"] if words == sent else [])
    assert readiness.gaps([]) == []
