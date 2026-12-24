"""
The platform's storage: one database file, one connection per thread (Connection), and the
helpers every part of a store shares. Each chatbot keeps its own tables in the same file with its
own store, on the same connection (the paediatric chatbot's: bots/paediatrics/src/shalamar_paediatrics/store/).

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
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from shalamar import migrate, settings
from shalamar.store.one_save import OneSave, Save

DB_PATH = settings.get().triage_db
BUSY = 30.0  # seconds a writer waits for another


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


def _written[T](row: T | None) -> T:
    """What was just written, read back: always there."""
    if row is None:
        raise LookupError("a row just written could not be read back")
    return row


# The tables are created and changed by the migrations (migrations/, src/shalamar/migrate.py),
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
            row["subject"],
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
    _opened: list[tuple[threading.Thread, OneSave]]  # every thread's, to close them all
    _opened_lock: threading.RLock

    @property
    def db(self) -> OneSave:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            # Each connection is only used by the thread that opened it; another thread may
            # close it (close(), at shutdown), which sqlite3 otherwise refuses. The wait for another
            # writer is longer than a chatbot's time limit (plug.Description.time_limit).
            conn = sqlite3.connect(self.path, timeout=BUSY, check_same_thread=False, factory=OneSave)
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

    @contextlib.contextmanager
    def saving(self, save: Save | None = None) -> Iterator[Save]:
        """One message, one save (one_save.py): what is changed inside, on this thread, is kept together
        at its end, or not at all if anything fails or `save` is dropped. Inside another, part of it."""
        db = self.db
        if db.save is not None:
            yield db.save
            return
        save = save or Save()
        db.open(save)
        try:
            yield save
            db.keep()
        except BaseException:
            db.leave()
            raise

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
