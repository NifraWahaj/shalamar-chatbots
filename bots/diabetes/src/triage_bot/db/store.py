"""SQLite persistence for sessions, messages and the audit trail.

This is an additive layer. The triage engine is untouched: it still runs on the
in-memory Session object. SqliteSessionStore has the same interface as
session.manager.SessionStore, plus a persist() hook the orchestrator calls at
the end of each turn, so swapping one for the other is the only change needed
elsewhere.

What is stored:
  sessions   one row per conversation, with a snapshot of the patient state,
             the question history and the question currently on screen, which
             is what makes resume-after-restart possible
  turns      one row per patient turn, with the full audit record as JSON
  messages   every patient message and every bot message, in order
  facts, state_changes, rule_evaluations, questions_asked, decisions,
  guard_violations
             the audit record broken out into queryable rows

Only the standard library is used (sqlite3), so there is nothing extra to
install.
"""

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import List, Optional

from .. import config
from ..questions.selector import QuestionHistory
from ..session.manager import PendingQuestion, Session
from ..state.models import GlucoseReading, PatientState, Tri

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
DEFAULT_DB = "triage.db"


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # safer with concurrent reads
    return conn


def init_db(path: str) -> sqlite3.Connection:
    conn = connect(path)
    conn.executescript(SCHEMA_PATH.read_text())
    conn.commit()
    return conn


def _j(value) -> str:
    return json.dumps(value, default=str)


class SqliteSessionStore:
    """Session store backed by SQLite, with a small in-process cache."""

    def __init__(self, path: str = DEFAULT_DB, channel: str = "web"):
        self.path = path
        self.channel = channel
        self.conn = init_db(path)
        self._lock = threading.RLock()
        self._cache = {}

    # ---------------------------------------------------------------- reads

    def lock(self):
        return self._lock

    def get(self, session_id: str) -> Optional[Session]:
        with self._lock:
            if session_id in self._cache:
                return self._cache[session_id]
            try:
                row = self.conn.execute("SELECT * FROM sessions WHERE session_key = ?",
                                        (session_id,)).fetchone()
            except Exception as e:
                # a broken database must not stop a patient getting triaged
                print(f"[db] could not read session: {type(e).__name__}: {e}")
                return None
            if row is None:
                return None
            s = self._load(row)
            self._cache[session_id] = s
            return s

    def get_or_create(self, session_id: str, channel: Optional[str] = None) -> Session:
        with self._lock:
            s = self.get(session_id)
            if s is not None:
                return s
            try:
                ch = channel or self.channel
                self.conn.execute(
                    "INSERT OR IGNORE INTO users (channel, channel_user_id) VALUES (?, ?)", (ch, session_id))
                user_id = self.conn.execute(
                    "SELECT id FROM users WHERE channel = ? AND channel_user_id = ?",
                    (ch, session_id)).fetchone()["id"]
                self.conn.execute(
                    "INSERT INTO sessions (session_key, user_id, protocol_version) VALUES (?, ?, ?)",
                    (session_id, user_id, config.PROTOCOL_VERSION))
                self.conn.commit()
            except Exception as e:
                # fall back to a memory-only session for this conversation
                print(f"[db] could not create session: {type(e).__name__}: {e}")
            s = Session(session_id)
            self._cache[session_id] = s
            return s

    def list(self) -> List[Session]:
        with self._lock:
            try:
                rows = self.conn.execute(
                    "SELECT session_key FROM sessions ORDER BY updated_at DESC").fetchall()
            except Exception:
                return list(self._cache.values())
            return [self.get(r["session_key"]) for r in rows]

    def clear(self) -> None:
        """Wipe everything. Used by tests, not by the app."""
        with self._lock:
            for t in ("guard_violations", "decisions", "questions_asked", "rule_evaluations",
                      "state_changes", "facts", "messages", "turns", "sessions", "users"):
                self.conn.execute(f"DELETE FROM {t}")
            self.conn.commit()
            self._cache.clear()

    def _load(self, row) -> Session:
        """Rebuild a Session from its stored snapshot, so a chat can resume."""
        s = Session(row["session_key"])
        for name, value in json.loads(row["state_json"] or "{}").items():
            if name == "_glucose":
                s.state.glucose = GlucoseReading.from_dict(value)
                continue
            if name == "_glucose_pending":
                s.state.glucose_pending = value
                continue
            if name not in s.state.values:
                continue  # a variable that no longer exists in the registry
            try:
                s.state.values[name] = Tri.parse(value)
            except ValueError:
                continue
        hist = json.loads(row["history_json"] or "{}")
        s.history = QuestionHistory(asked=dict(hist.get("asked", {})),
                                    unresolved_attempts=dict(hist.get("unresolved_attempts", {})),
                                    accepted_unknown=set(hist.get("accepted_unknown", [])))
        pending = json.loads(row["pending_json"]) if row["pending_json"] else None
        if pending:
            s.pending = PendingQuestion(pending["question_id"], list(pending["shown_option_ids"]),
                                        bool(pending.get("clarification")))
        s.last_decision = json.loads(row["last_decision_json"]) if row["last_decision_json"] else None
        s.turn = row["turn_count"]
        s.greeted = bool(row["greeted"])
        s.audit = [json.loads(r["audit_json"]) for r in self.conn.execute(
            "SELECT audit_json FROM turns WHERE session_id = ? ORDER BY turn_no", (row["id"],))]
        s.processed_ids = {r["channel_message_id"] for r in self.conn.execute(
            "SELECT channel_message_id FROM messages WHERE session_id = ? AND channel_message_id IS NOT NULL",
            (row["id"],))}
        s.updated = time.time()
        return s

    # --------------------------------------------------------------- writes

    def persist(self, session: Session, record: dict, reply: dict, inp=None) -> None:
        """Write one completed turn. Called by the orchestrator; never raises."""
        try:
            with self._lock:
                self._persist(session, record, reply, inp)
        except Exception as e:  # persistence must never break a patient reply
            print(f"[db] could not persist turn: {type(e).__name__}: {e}")

    def _persist(self, session: Session, record: dict, reply: dict, inp) -> None:
        c = self.conn
        sid = c.execute("SELECT id FROM sessions WHERE session_key = ?", (session.session_id,)).fetchone()["id"]

        decision = record.get("decision")
        cur = c.execute(
            """INSERT INTO turns (session_id, turn_no, answered_question, nlu_mode, scope_boundary,
                                  current_tier, outcome_kind, audit_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, turn_no) DO UPDATE SET audit_json = excluded.audit_json""",
            (sid, record["turn"], record.get("answered_question"), record.get("nlu_mode"),
             record.get("scope_boundary"), record.get("current_tier"), record.get("kind"), _j(record)))
        turn_id = cur.lastrowid

        # the patient's message, then every message the bot sent back
        body = record.get("message") or ""
        if body:
            c.execute("""INSERT INTO messages (session_id, turn_id, direction, body, channel_message_id)
                         VALUES (?, ?, 'in', ?, ?)""",
                      (sid, turn_id, body, getattr(inp, "message_id", None)))
        for m in reply.get("messages", []):
            c.execute("INSERT INTO messages (session_id, turn_id, direction, body) VALUES (?, ?, 'out', ?)",
                      (sid, turn_id, m))
        q = reply.get("question")
        if q:
            c.execute("""INSERT INTO messages (session_id, turn_id, direction, body, kind, question_id, options_json)
                         VALUES (?, ?, 'out', ?, 'question', ?, ?)""",
                      (sid, turn_id, q["text"], q["id"], _j(q["options"])))

        for var, value in (record.get("extracted_facts") or {}).items():
            source = next((f["source"] for f in record.get("fact_sources", []) if f["variable"] == var), "")
            c.execute("INSERT INTO facts (turn_id, variable, value, source) VALUES (?, ?, ?, ?)",
                      (turn_id, var, value, source))

        for ch in record.get("state_changes", []):
            c.execute("""INSERT INTO state_changes (turn_id, variable, previous_value, new_value, source)
                         VALUES (?, ?, ?, ?, ?)""",
                      (turn_id, ch["variable"], ch["previous"], ch["new"], ch["source"]))

        for rid, detail in (record.get("rule_details") or {}).items():
            c.execute("""INSERT INTO rule_evaluations (turn_id, rule_id, tier, status, missing_json)
                         VALUES (?, ?, ?, ?, ?)""",
                      (turn_id, rid, detail["tier"], detail["status"], _j(detail.get("missing", []))))

        sel = record.get("question_selected")
        if sel:
            c.execute("""INSERT INTO questions_asked (turn_id, question_id, target_rule, target_tier,
                                                      missing_json, is_clarification, why)
                         VALUES (?, ?, ?, ?, ?, ?, ?)""",
                      (turn_id, sel["question_id"], sel.get("target_rule"), sel.get("target_tier"),
                       _j(sel.get("missing_variables", [])), int(bool(sel.get("is_clarification"))),
                       sel.get("why")))

        if decision:
            c.execute("""INSERT INTO decisions (turn_id, tier, rule_id, reason_code, via,
                                                all_triggered_json, needs_clinician_review)
                         VALUES (?, ?, ?, ?, ?, ?, ?)""",
                      (turn_id, decision.get("tier"), decision.get("rule_id"), decision.get("reason_code"),
                       decision.get("via"), _j(decision.get("all_triggered", [])),
                       int(bool(decision.get("needs_clinician_review")))))

        for v in record.get("guard_violations", []):
            c.execute("INSERT INTO guard_violations (turn_id, category, detail_json) VALUES (?, ?, ?)",
                      (turn_id, v.get("category", "unknown"), _j(v)))

        c.execute("""UPDATE sessions SET updated_at = datetime('now'), turn_count = ?, status = ?,
                                         greeted = ?, state_json = ?, history_json = ?,
                                         pending_json = ?, last_decision_json = ?
                     WHERE id = ?""",
                  (session.turn, "decided" if session.last_decision else "open", int(session.greeted),
                   _j(session.state.serialise()), _j(session.history.to_dict()),
                   _j(session.pending.__dict__) if session.pending else None,
                   _j(session.last_decision) if session.last_decision else None, sid))
        c.commit()

    # ------------------------------------------------------------- reporting

    def transcript(self, session_id: str) -> List[dict]:
        """Every message of a conversation, oldest first - what the UI replays."""
        with self._lock:
            return [dict(r) for r in self.conn.execute(
                """SELECT m.direction, m.body, m.kind, m.question_id, m.options_json, m.created_at
                   FROM messages m JOIN sessions s ON s.id = m.session_id
                   WHERE s.session_key = ? ORDER BY m.id""", (session_id,))]

    def summary(self) -> List[dict]:
        """One row per conversation, for the developer session list."""
        with self._lock:
            return [dict(r) for r in self.conn.execute(
                """SELECT s.session_key, u.channel, s.started_at, s.updated_at, s.turn_count, s.status,
                          s.last_decision_json
                   FROM sessions s JOIN users u ON u.id = s.user_id
                   ORDER BY s.updated_at DESC""")]
