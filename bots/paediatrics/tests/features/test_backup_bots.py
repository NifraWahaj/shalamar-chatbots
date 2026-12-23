"""Each chatbot's own database is backed up with the main one.

uv run pytest tests/features/test_backup_bots.py
"""

import sqlite3

import maintenance
from shalamar_paediatrics.store import SQLiteStore


def test_bot_databases_are_backed_up_and_14_kept(check, tmp_path, monkeypatch):
    db = tmp_path / "triage.db"
    SQLiteStore(db)
    with sqlite3.connect(tmp_path / "sample.db") as bot:
        bot.execute("CREATE TABLE session (id TEXT)")
        bot.execute("INSERT INTO session VALUES ('patient')")
    monkeypatch.setattr(maintenance, "DB", db)
    monkeypatch.setattr(maintenance, "BACKUPS", tmp_path / "backups")
    (tmp_path / "backups").mkdir()
    for day in range(1, 17):
        (tmp_path / "backups" / f"sample-2026-01-{day:02d}.db").write_bytes(b"")
    maintenance.backup()
    copies = sorted(p.name for p in (tmp_path / "backups").glob("sample-*.db"))
    check("the last 14 kept", len(copies), 14)
    newest = tmp_path / "backups" / copies[-1]
    with sqlite3.connect(newest) as copy:
        check("today's copy holds the bot's data", copy.execute("SELECT id FROM session").fetchall(), [("patient",)])
    check("the main database still backed up", any((tmp_path / "backups").glob("triage-*.db")), True)
