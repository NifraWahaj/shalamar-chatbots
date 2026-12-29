"""The platform in its own words: no chatbot's names in its tables, and no chatbot as a default
(migrations/versions/pf0001_platform.py).

- Every column of the platform's tables is one of the names below: a new one is added here on
  purpose, and a chatbot's (a child, an assessment) is refused.
- No chatbot's programme is written into the platform: not as a column's default, nor in its code
  (docstrings and comments, which may name one as an example, aside). The programmes checked are
  those of every chatbot in bots/, from their own descriptions.
- A number is registered for the programmes it is given, and keeps them when registered again.

    uv run pytest tests/features/test_generic_names.py
"""

from __future__ import annotations

import ast
import contextlib
import sqlite3
import tomllib
from pathlib import Path

from shalamar import migrate, plug
from shalamar.store import PlatformStore

ROOT = Path(__file__).resolve().parents[2]

# Each platform table's columns. A name a chatbot uses for its own records (child_id,
# assessment_id) is never one of them.
COLUMNS = {
    "access_code": {"programme", "subject", "phone", "otp_hash", "otp_expires_at", "verified_at", "issued_by", "issued_at"},
    "access_policy": {"version", "policy", "changed_by", "changed_at", "note"},
    "alert": {"id", "at", "kind", "level", "title", "detail", "subject", "sender_id", "key", "seen_at", "seen_by", "for_role", "for_staff", "programme", "case_ref"},
    "announcement": {"id", "kind", "text", "audience", "audience_label", "sent_by", "sent_at"},
    "announcement_delivery": {"announcement_id", "phone", "channel", "status"},
    "api_key": {"id", "name", "key_hash", "created_by", "created_at", "revoked_at", "last_used_at"},
    "arrived": {"id", "sender_id", "at"},  # pf0005
    "audit": {"id", "at", "channel", "sender_id", "action", "subject", "detail", "actor", "prev_hash", "hash", "family"},
    "case_assignment": {"case_ref", "assignee_id", "assignee_name", "status", "assigned_by", "assigned_at", "reviewed_by", "reviewed_at", "note"},
    "case_number": {"programme", "ref", "number"},
    "consent": {"phone", "programme", "answer", "at", "study", "study_at"},
    "doctor_chat": {"channel", "sender_id", "by", "until"},
    "enrolment": {"phone", "mr_number", "otp_hash", "otp_expires_at", "enabled", "enrolled_by", "created_at", "verified_at", "programmes"},
    "family_history": {"id", "household_id", "subject", "action", "words", "at"},
    "family_language": {"phone", "language", "chosen_at", "read_aloud"},
    "family_signin": {"phone", "failures", "locked_until"},
    "hold": {"household_id", "programme", "at", "by", "note", "after_id"},
    "household": {"id", "channel", "sender_id", "created_at"},
    "household_phone": {"phone", "household_id", "relation", "created_at"},
    "message": {"id", "channel", "sender_id", "case_ref", "direction", "kind", "text", "data", "at", "programme"},  # pf0003
    "outbox": {"id", "channel", "sender_id", "text", "created_at", "sent_at"},
    "pause": {"programme", "at", "by", "reason", "note", "finishing"},
    "person": {"id", "programme", "phone", "details", "added_by", "added_at"},  # pf0004
    "doctor_finding": {"programme", "case_ref", "household_id", "outcome", "findings", "hospital", "by_name", "at"},  # pf0007
    "study_code": {"programme", "number", "subject", "household_id"},  # pf0007
    "reminder_course": {"id", "programme", "case_ref", "case_number", "subject", "name", "channel", "sender_id", "medicine", "strength", "dose", "per_day", "times", "food", "days", "start_date", "reminder", "prescribed_by", "entered_by", "entered_by_id", "status", "stopped_by", "stopped_at", "created_at"},  # pf0006
    "reminder_message": {"id", "course_id", "kind", "day", "dose_time", "due_at", "status", "answer", "note", "sent_at", "answered_at"},  # pf0006
    "reply": {"id", "channel", "sender_id", "programme", "message_id", "case_ref", "token", "items", "sent", "at", "done_at"},  # pf0012, pf0013
    "route": {"phone", "bot", "menu_open", "finished", "last_at"},
    "seen_message": {"id", "at"},
    "session": {"token_hash", "staff_id", "created_at", "expires_at"},
    "signup": {"phone", "asking", "told", "at"},
    "staff": {"id", "username", "name", "role", "password_hash", "active", "failures", "locked_until", "created_at", "created_by", "last_login", "job_title", "programmes"},
    "unavailable_notice": {"kind", "since", "channel", "sender_id", "programme", "at"},
}  # fmt: skip


def _tables(path: Path) -> dict[str, list[tuple]]:
    with contextlib.closing(sqlite3.connect(path)) as db:
        names = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "AND name NOT LIKE 'alembic_version%'")]  # fmt: skip
        return {t: list(db.execute(f"PRAGMA table_info({t})")) for t in names}


def _chatbot_programmes() -> set[str]:
    """Every chatbot in bots/, by its own description (each package's `bot` module)."""
    found = set()
    for pyproject in sorted(ROOT.glob("bots/*/pyproject.toml")):
        package = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["name"].replace("-", "_")
        found |= {d.programme for d in plug.declared([f"{package}.bot"])}
    return found


def test_every_platform_column_is_one_of_its_own(check, tmp_path):
    tables = _tables(tmp_path / "p.db") if migrate.upgrade(tmp_path / "p.db") is None else {}
    check("the platform's tables", set(tables), set(COLUMNS))
    for table, columns in tables.items():
        check(f"{table}: its columns", {c[1] for c in columns}, COLUMNS.get(table, set()))


def test_no_chatbot_is_a_default_or_written_into_the_platform(check, tmp_path):
    programmes = _chatbot_programmes()
    check("each chatbot in bots/ is read", len(programmes), len(list(ROOT.glob("bots/*/pyproject.toml"))))
    migrate.upgrade(tmp_path / "p.db")
    defaults = {f"{t}.{c[1]}": c[4] for t, cs in _tables(tmp_path / "p.db").items() for c in cs if c[4]}
    check("no column defaults to a chatbot", {k: v for k, v in defaults.items() if v.strip("'") in programmes}, {})
    written = []
    for path in sorted((ROOT / "src" / "shalamar").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {
            id(n.body[0].value)
            for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
        }  # fmt: skip
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                hits = [p for p in programmes if p in n.value]
                written += [f"{path.relative_to(ROOT)}:{n.lineno} {p}" for p in hits]
    check("no chatbot's programme in the platform's code", written, [])


def test_registering_a_number_names_its_programmes(check, tmp_path):
    with contextlib.closing(PlatformStore(tmp_path / "p.db")) as store:
        store.enrol("923000007002", "", "", "2099-01-01T00:00:00+00:00", programmes={"sample"})
        check("only those it was registered for", store.programmes("923000007002"), {"sample"})
        store.enrol("923000007002", "", "", "2099-01-01T00:00:00+00:00", programmes={"other"})
        check("registered again: those it had, and these", store.programmes("923000007002"), {"sample", "other"})
