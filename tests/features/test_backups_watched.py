"""Administrators learn that backups stopped: System status shows the copy on the other server
(deploy/offsite-backup.sh reports it through tools/maintenance.py), and a late or failed backup raises
one alert a day for administrators.

    uv run pytest tests/features/test_backups_watched.py
"""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

import maintenance
from shalamar import health, restore, settings
from shalamar.store import PlatformStore


def _ago(hours: float) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat(timespec="seconds")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The backups folder of a server that also sends copies elsewhere, its own backup made today."""
    monkeypatch.setattr(maintenance, "BACKUPS", tmp_path)
    monkeypatch.setattr(health, "BACKUP_INFO", tmp_path / "last.json")
    monkeypatch.setenv("OFFSITE_BACKUPS", "1")
    settings.get.cache_clear()
    (tmp_path / "last.json").write_text(json.dumps({"at": _ago(1), "file": "a.db"}))
    (tmp_path / "restore_check.json").write_text(json.dumps({"at": _ago(1), "file": "a.db", "ok": True}))
    yield tmp_path
    monkeypatch.undo()
    settings.get.cache_clear()


def test_the_copy_on_the_other_server_is_reported(check, folder):
    check("none sent yet", health.check_offsite()[0], "fail")
    maintenance.main(["--offsite-sent"])
    check("one sent", health.check_offsite(), ("ok", "Last copy sent within the last hour."))
    maintenance.main(["--offsite-failed", "connecting to the backup server"])
    check(
        "a run that failed says at what, and when one last worked",
        health.check_offsite(),
        (
            "fail",
            "The last copy to the backup server failed while connecting to the backup server. "
            "Last copy sent within the last hour.",
        ),
    )
    (folder / "offsite.json").write_text(json.dumps({"sent_at": _ago(50), "failed": ""}))
    check("none for two days", health.check_offsite(), ("fail", "Last copy sent 2 days ago. One is sent every night."))


def test_administrators_are_alerted_once_a_day(check, folder, tmp_path):
    store = PlatformStore(tmp_path / "triage.db")
    maintenance.main(["--offsite-sent"])
    health.alert_backups(store)
    check("nothing while both work", store.alerts(), [])

    maintenance.main(["--offsite-failed", "sending the backup"])
    health.alert_backups(store)
    health.alert_backups(store)
    raised = store.alerts()
    check("one alert, however often it looks", [a["title"] for a in raised], [health.BACKUPS_STOPPED])
    check("for administrators, urgent", (raised[0]["for_role"], raised[0]["level"]), ("admin", "bad"))
    check("others do not see it", store.alerts(admin=False), [])

    (folder / "last.json").write_text(json.dumps({"at": _ago(60), "file": "a.db"}))
    health.alert_backups(store)
    check("the daily backup has one of its own", len(store.alerts()), 2)


def test_a_server_that_sends_no_copies_is_not_asked_for_one(check, folder, monkeypatch):
    monkeypatch.setenv("OFFSITE_BACKUPS", "")
    settings.get.cache_clear()
    check("not in System status", "Off-server backups" in dict(health.checks()), False)


def test_a_chatbots_own_damaged_backup_fails_the_test_restore(check, tmp_path):
    PlatformStore(tmp_path / "triage-2026-12-24.db").close()
    with sqlite3.connect(tmp_path / "sample-2026-12-24.db") as own:
        own.execute("CREATE TABLE x (y)")
    whole = restore.check(tmp_path / "triage-2026-12-24.db")
    check(
        "whole, and it needs no table of any one chatbot",
        (whole["ok"], whole["detail"][:19]),
        (True, "Restored and opened"),
    )
    (tmp_path / "sample-2026-12-24.db").write_bytes(b"SQLite format 3\0" + b"x" * 5000)
    broken = restore.check(tmp_path / "triage-2026-12-24.db")
    check("named when damaged", broken["detail"], "A chatbot's own backup is damaged: sample-2026-12-24.db.")
