"""
Upkeep: a daily backup of the database, test-restored as soon as it is made, a daily audit check,
and logs kept from growing forever.

    python3 tools/maintenance.py            # what the daily service runs
    python3 tools/maintenance.py --backup   # take a backup now, whatever the day

Backups are daily: the service runs every day and takes a backup when the last one is 20 hours
old or more (not a full 24, so a run a little early does not skip a day). They go to data/backups/triage-YYYY-MM-DD.db,
made with SQLite's own backup, so a copy taken while the bot is writing is still consistent.
The last 14 are kept (two weeks); older ones are deleted. The safety copies taken before a family
is removed, a number is changed or the database is upgraded (data/backups/before-*.db) are
deleted once they are 14 days old, every day whether or not a backup is due,
so a removed family is gone from every copy within two weeks. data/ is never committed:
it holds patient data. Each new backup is then restored into a scratch folder and checked
(src/shalamar/restore.py), so System status can say it would really come back.

The audit log is checked end to end, and its latest fingerprint (the "chain
head") is written to audit_seal.log beside the database (data/), one line a day.
That file sits outside the database, so an edit to old audit entries cannot be hidden by
re-sealing the whole log: the heads recorded earlier would no longer appear.

A log over 5 MB is copied to .1 (then .2, .3) and emptied in place. The
services write with >> (append), so emptying the file under them is safe.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import clock, migrate, restore

DB = Path(os.environ.get("TRIAGE_DB") or ROOT / "data" / "triage.db")
BACKUPS = DB.parent / "backups"
LOGS = ROOT / "deploy" / "logs"
KEEP_BACKUPS = 14  # daily backups: two weeks
KEEP_SAFETY_DAYS = 14  # the copies before a removal, a number change or an upgrade
BACKUP_EVERY_HOURS = 20
LOG_LIMIT = 5 * 1024 * 1024
KEEP_LOGS = 3


def backup_bots() -> list[Path]:
    """Each chatbot's own database next to the main one (any other .db file there), backed up the same
    way under its own name, the last KEEP_BACKUPS kept."""
    made = []
    for db in sorted(DB.parent.glob("*.db")):
        if db == DB:
            continue
        out = BACKUPS / f"{db.stem}-{clock.today().isoformat()}.db"
        with contextlib.closing(sqlite3.connect(db)) as src, contextlib.closing(sqlite3.connect(out)) as dst:
            src.backup(dst)
        for old in sorted(BACKUPS.glob(f"{db.stem}-*.db"))[:-KEEP_BACKUPS]:
            old.unlink()
        made.append(out)
    return made


def clear_safety_copies(now: float | None = None) -> list[str]:
    """Delete the safety copies (before-*.db) older than KEEP_SAFETY_DAYS; their names."""
    now = time.time() if now is None else now
    gone = []
    for old in sorted(BACKUPS.glob("before-*.db")):
        if now - old.stat().st_mtime > KEEP_SAFETY_DAYS * 86400:
            old.unlink()
            gone.append(old.name)
    return gone


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def backup() -> Path:
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup_bots()
    out = BACKUPS / f"triage-{clock.today().isoformat()}.db"
    src, dst = sqlite3.connect(DB), sqlite3.connect(out)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    # Check the copy opens and has the records, rather than trusting it.
    with contextlib.closing(sqlite3.connect(out)) as copy:
        n = copy.execute("SELECT COUNT(*) FROM message").fetchone()[0]
    for old in sorted(BACKUPS.glob("triage-*.db"))[:-KEEP_BACKUPS]:
        old.unlink()
    (BACKUPS / "last.json").write_text(
        json.dumps(
            {
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "file": out.name,
                "bytes": out.stat().st_size,
                "messages": n,
            }
        )
    )
    return out


def rotate_logs() -> list[str]:
    done = []
    for log in LOGS.glob("*.log"):
        if log.stat().st_size < LOG_LIMIT:
            continue
        for i in range(KEEP_LOGS - 1, 0, -1):
            older = log.with_suffix(f".log.{i}")
            if older.exists():
                older.replace(log.with_suffix(f".log.{i + 1}"))
        shutil.copyfile(log, log.with_suffix(".log.1"))
        with Path(log).open("r+", encoding="utf-8", errors="replace") as f:
            f.truncate(0)
        done.append(log.name)
    return done


def seal_audit() -> str:
    """Check the audit chain and record today's head outside the database."""
    from shalamar.store import PlatformStore

    v = PlatformStore(DB).verify_audit()
    line = f"{datetime.now(UTC).isoformat(timespec='seconds')}  " + (
        f"intact  {v['checked']} entries  head {v['head']}"
        if v["ok"]
        else f"BROKEN at entry {v['broken_at']} ({v['at']}) after {v['checked']} good entries"
    )
    with (DB.parent / "audit_seal.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    return "audit intact" if v["ok"] else f"AUDIT BROKEN at entry {v['broken_at']}"


def record_offsite(failed: str = "") -> None:
    """What deploy/offsite-backup.sh reports: the copy arrived, or what it was doing when it failed.
    System status and the alerts read it (src/shalamar/health.py)."""
    where = BACKUPS / "offsite.json"
    try:
        sent_at = json.loads(where.read_text(encoding="utf-8")).get("sent_at")
    except (OSError, ValueError):
        sent_at = None
    if not failed:
        sent_at = datetime.now(UTC).isoformat(timespec="seconds")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    where.write_text(json.dumps({"sent_at": sent_at, "failed": failed}), encoding="utf-8")


def backup_due() -> bool:
    """True when no backup has been made in the last 20 hours."""
    try:
        last = datetime.fromisoformat(json.loads((BACKUPS / "last.json").read_text(encoding="utf-8"))["at"])
    except Exception:
        return True
    return (datetime.now(UTC) - last).total_seconds() >= BACKUP_EVERY_HOURS * 3600


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--offsite-sent"]:
        record_offsite()
        return 0
    if argv[:1] == ["--offsite-failed"]:
        record_offsite(" ".join(argv[1:]) or "it was sent")
        return 0
    # The tables as this version expects them, as when the services start (a new database, or
    # maintenance running before the services on a fresh machine).
    migrate.upgrade(DB)
    done = "backup not due"
    if "--backup" in argv or backup_due():
        made = backup()
        tried = restore.check(made)
        restore.record(tried, BACKUPS)
        done = f"backup {made.name}, " + ("test-restored" if tried["ok"] else f"RESTORE FAILED: {tried['detail']}")
    cleared = clear_safety_copies()
    if cleared:
        done += f"; deleted {_count(len(cleared), 'safety copy', 'safety copies')} over {KEEP_SAFETY_DAYS} days old"
    sealed = seal_audit()
    rotated = rotate_logs()
    print(
        f"{clock.local(clock.now()):%Y-%m-%d %H:%M}  {done}; {sealed}"
        + (f"; rotated {', '.join(rotated)}" if rotated else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
