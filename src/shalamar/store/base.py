"""
Persistent storage for households, children and assessments.

Everything the assistant learns is written here. Two things drove the shape:

  1. Every assessment is kept in full, permanently. It is a clinical record.
     A fever three weeks ago is not "stale data" - repeated presentations are
     themselves a signal, and you can only see them if you kept them.

  2. Kept is not the same as still true. A stored fact may only be carried
     into a new assessment if the rules file marks it `carry_forward`. Age
     carries (recomputed from date of birth); today's fever does not.

Store is the interface; SQLiteStore is the implementation. SQLite is
comfortable into the millions of rows - its real limit is concurrent
writers, not volume - so the swap to PostgreSQL is a second implementation
of this interface rather than a rewrite of everything above it.

NOTE ON PATIENT DATA: rows here are written in the clear. Before this holds
real patient data it needs encryption at rest (SQLCipher, or full-disk on a
controlled machine) - see docs. Nothing here should reach a shared machine
as-is.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import sqlite3
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from shalamar import migrate, settings

DB_PATH = settings.get().triage_db


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex


def normalise_phone(sender_id: str) -> str:
    """Digits only, with the local and international spellings collapsed."""
    digits = "".join(c for c in (sender_id or "") if c.isdigit())
    if digits.startswith("0") and len(digits) == 11:
        digits = "92" + digits[1:]
    return digits


def identity(channel: str, sender_id: str) -> tuple[str, str]:
    """Canonical identity for a sender.

    A household is identified by its phone number; the channel is only how
    they reached us. The same family messaging from WhatsApp and opening the
    web page must land in the same household, or a child registered on one
    is invisible on the other.

    Anything that is not a phone number (a browser session with no number)
    stays scoped to its own channel.
    """
    digits = normalise_phone(sender_id)
    if len(digits) < 9:
        return channel, sender_id
    return "phone", digits


@dataclass
class Child:
    id: str
    household_id: str
    label: str
    dob: str | None = None
    age_months_recorded: float | None = None
    age_recorded_at: str | None = None
    emr_id: str | None = None
    # "registered": entered by Shalamar staff (or, later, read from the EMR).
    # "parent": added during a conversation, so not on Shalamar's record.
    source: str = "parent"

    def age_months(self, at: datetime | None = None) -> float | None:
        """Current age, recomputed rather than remembered.

        A stored number would silently rot - a child recorded as 11 months
        crosses the 12-month breathing threshold without anyone editing the
        record. Date of birth is preferred; where only an age was given we
        add the months elapsed since it was recorded.
        """
        at = at or datetime.now(UTC)
        if self.dob:
            born = datetime.fromisoformat(self.dob).replace(tzinfo=UTC)
            return (at - born).days / 30.4375
        if self.age_months_recorded is not None and self.age_recorded_at:
            rec = datetime.fromisoformat(self.age_recorded_at)
            if rec.tzinfo is None:
                rec = rec.replace(tzinfo=UTC)
            return self.age_months_recorded + (at - rec).days / 30.4375
        return None


@dataclass
class Assessment:
    id: str
    child_id: str
    started_at: str
    completed_at: str | None = None
    colour: str | None = None
    action: str | None = None
    escalated: bool = False
    state: str = "active"
    facts: dict = field(default_factory=dict)


def _written[T](row: T | None) -> T:
    """What was just written, read back: always there."""
    if row is None:
        raise LookupError("a row just written could not be read back")
    return row


class Store(ABC):
    """What the conversation layer needs. Implement again for PostgreSQL."""

    @abstractmethod
    def household_for(self, channel: str, sender_id: str) -> str: ...
    @abstractmethod
    def children(self, household_id: str) -> list[Child]: ...
    @abstractmethod
    def add_child(self, household_id: str, label: str, *, dob=None, age_months=None) -> Child: ...
    @abstractmethod
    def get_child(self, child_id: str) -> Child | None: ...
    @abstractmethod
    def start_assessment(self, child_id: str) -> Assessment: ...
    @abstractmethod
    def record_fact(self, assessment_id: str, name: str, value, source: str, evidence: str = "") -> None: ...
    @abstractmethod
    def add_parent_words(self, assessment_id: str, text: str) -> None: ...
    @abstractmethod
    def sources(self, assessment_id: str) -> dict:
        """How each fact in this assessment was obtained."""

    @abstractmethod
    def complete_assessment(self, assessment_id: str, result, rules_version: str | None = None) -> None: ...
    @abstractmethod
    def history(self, child_id: str, limit: int = 10) -> list[Assessment]: ...
    @abstractmethod
    def get_conversation(self, channel: str, sender_id: str) -> dict | None: ...
    @abstractmethod
    def save_conversation(self, channel: str, sender_id: str, **fields) -> None: ...
    @abstractmethod
    def clear_conversation(self, channel: str, sender_id: str) -> None: ...
    @abstractmethod
    def abandon_assessment(self, assessment_id: str) -> None: ...
    @abstractmethod
    def seen_message(self, message_id: str) -> bool: ...
    @abstractmethod
    def enrol(self, phone: str, mr_number: str, otp_hash: str, otp_expires_at: str, by: str = "") -> None: ...
    @abstractmethod
    def enrolment(self, phone: str) -> dict | None: ...
    @abstractmethod
    def grant_access(self, phone: str) -> None: ...
    @abstractmethod
    def set_enabled(self, phone: str, enabled: bool) -> bool: ...
    @abstractmethod
    def enrolments(self) -> list[dict]: ...
    @abstractmethod
    def audit(self, action: str, *, channel="", sender_id="", child_id="", detail="", actor="") -> None: ...


# The tables are created and changed by the migrations (migrations/versions/, src/shalamar/migrate.py),
# never here: every database, new or old, is brought to the same schema the same way.


def audit_hash(prev: str, row: dict) -> str:
    """The fingerprint of one audit entry, which includes the entry before it."""
    body = json.dumps(
        [
            prev,
            row["at"],
            row["channel"],
            row["sender_id"],
            row["action"],
            row["child_id"],
            row["detail"],
            row["actor"],
            # The family an entry is about (0006). Entries from before it have none, and their
            # fingerprints stay as they were.
            *([row["family"]] if row.get("family") else []),
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _actor_from(detail: str) -> str:
    """The staff username at the end of an older entry ("... by admin")."""
    m = re.search(r"\bby ([A-Za-z0-9._]+)$", detail or "")
    return m.group(1) if m else ""


def _only_the_owner(path: Path) -> None:
    """Shut everyone but this account out of a file or folder holding patient data.

    A Mac with a second account on it, which this one has, lets any of them read a file left
    at the usual 644. Missing files and filesystems that do not carry permissions are not an
    error: the database still has to open.
    """
    try:
        if path.is_dir():
            path.chmod(0o700)
        elif path.exists():
            path.chmod(0o600)
    except OSError:
        pass


class Connection:
    """One database file, one connection per thread: what every part of the store builds on."""

    _local: threading.local  # this thread's connection
    _opened: list[tuple[threading.Thread, sqlite3.Connection]]  # every thread's, to close them all
    _opened_lock: threading.RLock

    @property
    def db(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            # Each connection is only used by the thread that opened it; another thread may
            # close it (close(), at shutdown), which sqlite3 otherwise refuses.
            conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
            with self._opened_lock:
                # The servers' worker threads come and go all day. A finished thread's
                # connection is never used again, so close it here: kept open, they
                # piled up until the process ran out of files and the staff pages stopped.
                live = []
                for thread, old in self._opened:
                    if thread.is_alive():
                        live.append((thread, old))
                    else:
                        old.close()
                live.append((threading.current_thread(), conn))
                self._opened = live
        return conn

    def close(self) -> None:
        """Close every connection this store opened, on any thread: at shutdown, and in tests."""
        with self._opened_lock:
            self._closed = True
            opened, self._opened = self._opened, []
            for _, conn in opened:
                conn.close()
            self._local = threading.local()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __init__(self, path: Path = DB_PATH):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        _only_the_owner(path.parent)
        # One connection per thread. The servers handle requests on several
        # threads at once, and a single shared connection used by two of
        # them together fails ("bad parameter or other API misuse"), which
        # showed as a blank page. WAL lets the connections read alongside a
        # writer; busy_timeout makes a second writer wait rather than fail.
        self._local = threading.local()
        self._opened = []
        self._opened_lock = threading.RLock()
        migrate.upgrade(path)  # the tables, created or brought up to date (migrations/)
        self.db.execute("PRAGMA journal_mode=WAL")
        # sqlite makes its files readable by everyone on the machine, which for this database
        # means every child's name, phone number and answers. WAL means three files, and the
        # -wal one holds writes that have not reached the main file yet, so all three matter.
        for part in ("", "-wal", "-shm"):
            _only_the_owner(path.with_name(path.name + part))

    def backup_to(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # closing(): a sqlite3 connection used as a context manager commits, but stays open.
        with contextlib.closing(sqlite3.connect(path)) as dst:
            self.db.backup(dst)
        _only_the_owner(path)
