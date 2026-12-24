"""
Restoring a backup, practised: proof that the daily backup could be put back.

    uv run python -m shalamar.restore                                   # the latest backup
    uv run python -m shalamar.restore data/backups/triage-2025-10-27.db # a particular one

A backup nobody has ever restored is a hope, not a backup. This copies one into a scratch folder,
never near the live database, and does to the copy what a real restore does when the services
start on it: SQLite checks the file is whole, the migrations bring it up to this version, and the
store opens it. Then the audit chain is walked end to end and the records are counted. The
result is written beside the backups (restore_check.json), System status shows it
(health.check_backup), and tools/maintenance.py runs this after every daily backup.

Restoring for real is in docs/installation-guide.md: stop the services, move the
live database aside, copy the backup into its place, start the services.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import migrate, settings
from shalamar.store import PlatformStore

# What a restored copy is expected to hold, counted so the result shows it is not empty.
TABLES = ("message", "enrolment", "staff", "audit")
RESULT_NAME = "restore_check.json"


def backups_folder() -> Path:
    return settings.get().triage_db.parent / "backups"


def latest(folder: Path | None = None) -> Path | None:
    """The newest backup (triage-YYYY-MM-DD.db), or None if there is none."""
    found = sorted((folder or backups_folder()).glob("triage-*.db"))
    return found[-1] if found else None


def _damaged_beside(backup: Path) -> list[str]:
    """The chatbots' own databases backed up on the same day (tools/maintenance.py, backup_bots) that
    do not open whole. What is in them is each chatbot's to know."""
    day = backup.stem[-10:]
    bad = []
    for other in sorted(backup.parent.glob(f"*-{day}.db")):
        if other == backup or other.name.startswith("before-"):
            continue
        with tempfile.TemporaryDirectory(prefix="shalamar-restore-") as scratch:
            copy = shutil.copyfile(other, Path(scratch) / other.name)
            try:
                with contextlib.closing(sqlite3.connect(copy)) as db:
                    whole = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            except sqlite3.DatabaseError:
                whole = False
        if not whole:
            bad.append(other.name)
    return bad


def check(backup: Path) -> dict:
    """Restore `backup` into a scratch folder and check the copy. Never touches the backup itself."""
    result: dict = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "file": backup.name,
        "ok": False,
        "detail": "",
        "counts": {},
    }
    with tempfile.TemporaryDirectory(prefix="shalamar-restore-") as scratch:
        copy = Path(scratch) / "triage.db"
        try:
            shutil.copyfile(backup, copy)
            with contextlib.closing(sqlite3.connect(copy)) as db:
                whole = db.execute("PRAGMA integrity_check").fetchone()[0]
            if whole != "ok":
                result["detail"] = f"The file is damaged ({whole})."
                return result
            store = PlatformStore(copy)  # brings it to this version's migrations, as a service would
            try:
                audit = store.verify_audit()
                result["counts"] = {t: store.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}  # noqa: S608 - fixed names
            finally:
                store.close()
        except (OSError, sqlite3.DatabaseError, migrate.MigrationError) as exc:
            result["detail"] = f"It could not be opened ({exc})."
            return result
    if not audit["ok"]:
        result["detail"] = f"The audit log in it is broken at entry {audit['broken_at']}."
        return result
    if damaged := _damaged_beside(backup):
        result["detail"] = f"A chatbot's own backup is damaged: {', '.join(damaged)}."
        return result
    result["ok"] = True
    c = result["counts"]
    result["detail"] = (
        f"Restored and opened: {c['message']} messages, "
        f"{c['enrolment']} families, {c['staff']} staff; audit log intact ({audit['checked']} entries)."
    )
    return result


def record(result: dict, folder: Path | None = None) -> Path:
    """Keep the result where System status reads it."""
    folder = folder or backups_folder()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / RESULT_NAME
    out.write_text(json.dumps(result), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    backup = Path(argv[0]) if argv else latest()
    if backup is None or not backup.is_file():
        print(f"No backup to restore: {backup or backups_folder()}")
        return 1
    result = check(backup)
    record(result)
    print(f"{result['file']}: {'OK' if result['ok'] else 'FAILED'}. {result['detail']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
