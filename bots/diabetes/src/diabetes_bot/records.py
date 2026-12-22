"""What the diabetes chatbot has recorded, for the staff portal: each check, its outcome and its
conversation, read from the chatbot's own database file (diabetes.db), never written.

The chatbot keeps one session per patient and starts a new check in it when the patient asks for
one ("new check", or a pick from the menu after an outcome): that turn's audit record says
"restart". So a check is the run of turns from one restart to the next. A check is named
"d-<session row>-<first turn>", which never holds the patient's number.

The tier is the chatbot's own (its rules, Revision 2): 1 home management, 2 routine review in
about a week, 3 "Tier 2-URGENT" (urgent review, same day to 48 hours), 4 "Tier 3" emergency.
Patients never see a tier name; staff see these labels.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from diabetes_bot.adapter import DB_FILE
from triage_bot.rules import tiers

EMERGENCY, URGENT = tiers.EMERGENCY, tiers.URGENT
# Filled with "?" placeholders only, one per turn id.
_DECISIONS = """SELECT d.*, t.created_at FROM decisions d JOIN turns t ON t.id = d.turn_id
                WHERE d.turn_id IN ({marks}) ORDER BY d.id"""
_LAST_DECISION = "SELECT * FROM decisions WHERE turn_id IN ({marks}) ORDER BY id DESC LIMIT 1"


def _iso(stamp: str | None) -> str | None:
    """SQLite's UTC "YYYY-MM-DD HH:MM:SS" as an ISO time with its zone."""
    return f"{stamp.replace(' ', 'T')}+00:00" if stamp and "T" not in stamp else stamp


def tier_label(tier: int | None) -> str:
    return tiers.label(tier)


class DiabetesRecords:
    """Reads `diabetes.db` in `data_dir` (the folder of the platform's own database)."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / DB_FILE

    def _db(self) -> sqlite3.Connection | None:
        if not self.path.is_file():
            return None
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        return db

    def checks(self, patient: str | None = None) -> list[dict]:
        """Every check, oldest first (or only this patient's)."""
        db = self._db()
        if db is None:
            return []
        try:
            q = """SELECT s.id, s.session_key, s.pending_json FROM sessions s"""
            args: tuple = ()
            if patient:
                q += " WHERE s.session_key = ?"
                args = (patient,)
            out: list[dict] = []
            for s in db.execute(q, args).fetchall():
                out.extend(summary(c) for c in self._checks_of(db, s))
            return sorted(out, key=lambda c: c["started_at"] or "")
        finally:
            db.close()

    def latest(self, patient: str) -> dict | None:
        """This patient's newest check, if any."""
        found = self.checks(patient)
        return found[-1] if found else None

    def check(self, ref: str) -> dict | None:
        """One check with its conversation, or None."""
        try:
            _, session_id, first = ref.split("-")
            sid, start = int(session_id), int(first)
        except ValueError:
            return None
        db = self._db()
        if db is None:
            return None
        try:
            s = db.execute("SELECT id, session_key, pending_json FROM sessions WHERE id=?", (sid,)).fetchone()
            if s is None:
                return None
            found = next((c for c in self._checks_of(db, s) if c["first_turn"] == start), None)
            if found is None:
                return None
            turn_ids = found.pop("_turn_ids")
            marks = ",".join("?" * len(turn_ids)) or "NULL"
            found["messages"] = [
                {
                    "direction": m["direction"],
                    "kind": m["kind"],
                    "text": m["body"],
                    "options": [o.get("label", "") for o in json.loads(m["options_json"] or "[]")],
                    "at": _iso(m["created_at"]),
                }
                for m in db.execute(
                    f"SELECT * FROM messages WHERE session_id=? AND turn_id IN ({marks}) ORDER BY id",  # noqa: S608 - placeholders only
                    (sid, *turn_ids),
                )
            ]
            found["decisions"] = [
                {
                    "tier": d["tier"],
                    "tier_label": tier_label(d["tier"]),
                    "rule_id": d["rule_id"],
                    "reason_code": d["reason_code"],
                    "via": d["via"],
                    "needs_review": bool(d["needs_clinician_review"]),
                    "at": _iso(d["created_at"]),
                }
                for d in db.execute(
                    _DECISIONS.format(marks=marks),
                    turn_ids,
                )
            ]
            return found
        finally:
            db.close()

    def _checks_of(self, db: sqlite3.Connection, session: sqlite3.Row) -> list[dict]:
        turns = db.execute(
            "SELECT id, turn_no, created_at, audit_json FROM turns WHERE session_id=? ORDER BY turn_no",
            (session["id"],),
        ).fetchall()
        runs: list[list[sqlite3.Row]] = []
        for t in turns:
            events = json.loads(t["audit_json"] or "{}").get("events", [])
            if not runs or any(str(e).startswith("restart") for e in events):
                runs.append([])
            runs[-1].append(t)
        out = []
        for i, run in enumerate(runs):
            ids = [t["id"] for t in run]
            marks = ",".join("?" * len(ids))
            last = db.execute(_LAST_DECISION.format(marks=marks), ids).fetchone()
            newest = i == len(runs) - 1
            # The newest check is finished once it has an outcome and asks nothing more; an
            # earlier one ended when the next began.
            finished = last is not None and (not newest or session["pending_json"] is None)
            out.append(
                {
                    "ref": f"d-{session['id']}-{run[0]['turn_no']}",
                    "patient": session["session_key"],
                    "first_turn": run[0]["turn_no"],
                    "started_at": _iso(run[0]["created_at"]),
                    "last_at": _iso(run[-1]["created_at"]),
                    "turns": len(run),
                    "state": "complete" if finished else ("active" if newest else "abandoned"),
                    "tier": last["tier"] if last else None,
                    "tier_label": tier_label(last["tier"]) if last else "",
                    "rule_id": last["rule_id"] if last else None,
                    "reason_code": last["reason_code"] if last else None,
                    "needs_review": bool(last["needs_clinician_review"]) if last else False,
                    "_turn_ids": ids,
                }
            )
        return out


def summary(check: dict) -> dict:
    """A check without its internal turn ids."""
    return {k: v for k, v in check.items() if not k.startswith("_")}
