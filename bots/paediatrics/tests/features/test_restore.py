"""
Backups that are known to come back, and an address an uptime monitor can watch.

    uv run pytest tests/features/test_restore.py

A backup is only worth something if it can be restored, so each one is restored into a scratch
folder and checked (src/shalamar/restore.py), and System status says whether that worked.
Each service answers /health, so a monitor outside can tell within a minute that one has stopped.
"""

import contextlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
from helpers import router_for

from shalamar import health, restore, whatsapp
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923001234567"


def a_week_of_use(path):
    """A database with families, a check, staff and audit entries in it, as after some use."""
    store = SQLiteStore(path)
    conv = Conversation(Engine(), store, require_enrolment=False)
    conv.greeting("whatsapp", PHONE)
    conv.handle("whatsapp", PHONE, "my child has a cough")
    store.enrol("923009990000", "MR-1", "hash", "2099-01-01T00:00:00+00:00", by="Dr. Ahmed", programmes={"paediatrics"})
    store.audit("registered", sender_id="923009990000", detail="by Dr. Ahmed")
    return store


def test_restore(check, tmp_path, monkeypatch):
    live = a_week_of_use(tmp_path / "triage.db")
    folder = tmp_path / "backups"
    check("with no backups, there is nothing to restore", restore.latest(folder), None)
    for day in ("2025-10-20", "2025-10-27"):
        live.backup_to(folder / f"triage-{day}.db")
    newest = folder / "triage-2025-10-27.db"
    check("the newest backup is the one checked", restore.latest(folder), newest)

    before = newest.read_bytes()
    result = restore.check(newest)
    check("a good backup restores", result["ok"], True)
    check("with its records counted", (result["counts"]["message"] > 0, result["counts"]["enrolment"]), (True, 1))
    check("and its audit log intact", "audit log intact" in result["detail"], True)
    check("the backup itself is left exactly as it was", newest.read_bytes(), before)
    check(
        "nothing is left behind beside it",
        sorted(p.name for p in folder.iterdir()),
        ["triage-2025-10-20.db", "triage-2025-10-27.db"],
    )

    damaged = folder / "triage-2025-10-28.db"
    damaged.write_bytes(b"this is not a database at all" * 100)
    result = restore.check(damaged)
    check("a damaged backup does not restore", result["ok"], False)
    check("and says why", result["detail"].startswith("It could not be opened"), True)

    tampered = tmp_path / "tampered.db"
    live.backup_to(tampered)
    with contextlib.closing(sqlite3.connect(tampered)) as db:  # closed, so the change is in the file
        db.execute("UPDATE audit SET detail = 'by someone else' WHERE action = 'registered'")
        db.commit()
    result = restore.check(tampered)
    check("a backup whose audit log was changed is not trusted", result["ok"], False)
    check("the broken entry is named", "audit log in it is broken at entry" in result["detail"], True)

    out = restore.record({"ok": True, "file": "x.db"}, folder)
    check(
        "the result is kept beside the backups",
        (out.name, json.loads(out.read_text())["file"]),
        ("restore_check.json", "x.db"),
    )

    # The command, as maintenance and a person run it.
    monkeypatch.setattr(restore, "backups_folder", lambda: folder)
    damaged.unlink()
    check("run with no backup named, the newest is restored", restore.main([]), 0)
    check("its result recorded", json.loads((folder / "restore_check.json").read_text())["file"], newest.name)
    check("a backup that does not exist is reported", restore.main([str(folder / "missing.db")]), 1)
    damaged.write_bytes(b"x" * 100)
    check("a failed restore exits with an error", restore.main([str(damaged)]), 1)


def test_backup_status(check, tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    folder.mkdir()
    monkeypatch.setattr(health, "BACKUP_INFO", folder / "last.json")

    def write(name, **data):
        (folder / name).write_text(json.dumps(data))

    def hours_ago(n):
        return (datetime.now(UTC) - timedelta(hours=n)).isoformat(timespec="seconds")

    check("no backup yet", health.check_backup()[0], "fail")
    write("last.json", at=hours_ago(30), file="triage-2025-10-27.db")
    check(
        "a backup never test-restored is worth knowing",
        health.check_backup(),
        ("warn", "Last backup 30 hours ago. No backup has been test-restored yet."),
    )
    write("restore_check.json", at=hours_ago(29), file="triage-2025-10-27.db", ok=True, detail="Restored.")
    check(
        "a backup that restored", health.check_backup(), ("ok", "Last backup 30 hours ago; test-restored 29 hours ago.")
    )
    write("restore_check.json", at=hours_ago(29), file="triage-2025-10-26.db", ok=True, detail="Restored.")
    check(
        "a test-restore of an older backup does not vouch for the newest",
        health.check_backup(),
        ("warn", "Last backup 30 hours ago (triage-2025-10-27.db) has not been test-restored yet."),
    )
    write("restore_check.json", at=hours_ago(29), file="triage-2025-10-27.db", ok=False, detail="The file is damaged.")
    check(
        "a backup that did not restore is a failure",
        health.check_backup(),
        ("fail", "Last backup 30 hours ago, but triage-2025-10-27.db could not be restored: The file is damaged."),
    )
    write("last.json", at=hours_ago(24 * 3), file="triage-2025-10-25.db")
    check(
        "a backup more than 2 days old is late",
        health.check_backup()[1],
        "Last backup was 3 days ago; one is made every day.",
    )


def test_health_address(check, tmp_path, staff_app):
    conv = Conversation(Engine(), SQLiteStore(tmp_path / "health.db"), require_enrolment=True)
    apps = {
        "staff": staff_app,
        "whatsapp": whatsapp.create_app(router_for(conv)),
    }
    for service, app in apps.items():
        client = TestClient(app)
        got = client.get("/health")
        check(f"{service}: /health answers 200", got.status_code, 200)
        check(f"{service}: and says only that it is up", got.json(), {"status": "ok", "service": service})
        check(f"{service}: never cached", got.headers["cache-control"], "no-store")
        check(f"{service}: a monitor's HEAD request works too", client.head("/health").status_code, 200)

    check("the webhook still refuses a bare visit", TestClient(apps["whatsapp"]).get("/").status_code, 403)
    check("the staff pages still serve the app elsewhere", TestClient(apps["staff"]).get("/login").status_code, 200)

    class Unreadable:
        def execute(self, *a):
            raise sqlite3.OperationalError("disk I/O error")

    apps["whatsapp"].state.store = SimpleNamespace(db=Unreadable())
    got = TestClient(apps["whatsapp"]).get("/health")
    check("a service that cannot read its database answers 503", got.status_code, 503)
    check("saying only that it failed", got.json(), {"status": "fail", "service": "whatsapp"})
