"""One message, one save: everything a message changes is kept together, or not at all.

The parts of a store each commit as they go. Inside a save (`Connection.saving`) those commits wait
for its end, so a service stopped half-way leaves the family where they were before the message,
never a result without its alert. A save given up on (`Save.drop`, for a chatbot that took too long)
keeps nothing, and the work still going on is ended the next time it uses the database.

The database takes one writer at a time. From its first change, a save holds up every other writer
until it ends, so slow work (a call to another service) belongs before the first change."""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Sequence
from typing import Any, Literal

log = logging.getLogger("shalamar.store")

HELD_LONG = 1.0  # seconds a save may hold the database before it is logged


class GivenUp(RuntimeError):
    """This save was dropped: the work it was for goes no further."""


class Save:
    """What one message changes, from its first change to the commit that keeps it all."""

    def __init__(self) -> None:
        self.state: Literal["open", "keeping", "kept", "dropped"] = "open"
        self.alerts: list[dict] = []  # raised inside it (Staff.add_alert), for one that is dropped
        self.first_change = 0.0
        self.turn = threading.RLock()  # held for each statement, and for the commit
        self.deciding = threading.Lock()  # held only to change `state`: kept or dropped, never both
        self.connection: OneSave | None = None

    def drop(self) -> bool:
        """Give up on it, from any thread: nothing of it is kept. False if it already was. Never waits
        for the database: a statement that is waiting for another writer has changed nothing, and
        its own thread undoes the rest when it returns."""
        if not self._dropping():
            with self.turn:  # being committed: wait for the end of it
                return self.state != "kept"
        if connection := self.connection:
            connection.interrupt()  # a statement still running
            if self.turn.acquire(blocking=False):
                try:
                    connection.undo()
                finally:
                    self.turn.release()
        return True

    def dropped(self) -> bool:
        return self.state == "dropped"

    def _dropping(self) -> bool:
        with self.deciding:
            if self.state in ("keeping", "kept"):
                return False
            self.state = "dropped"
            return True

    def keeping(self) -> None:
        """Its commit begins, unless it was dropped: from here on it is too late to drop it."""
        with self.deciding:
            if self.state == "dropped":
                raise GivenUp
            self.state = "keeping"


class OneSave(sqlite3.Connection):
    """A connection whose commits wait while a save is open on it."""

    save: Save | None = None
    _points = 0

    # ---- the save ------------------------------------------------------------------------------
    def open(self, save: Save) -> None:
        with save.turn:
            if save.state == "dropped":  # before it began: its thread had been busy
                raise GivenUp
            save.connection = self
            self.save = save

    def keep(self) -> None:
        """The save is over: everything in it is kept."""
        save = self.save
        if save is None:
            return
        with save.turn:
            save.keeping()
            super().commit()
            save.state = "kept"
        self._close(save)

    def leave(self) -> None:
        """The save failed, or was dropped: nothing in it is kept."""
        if save := self.save:
            with save.turn:
                save.state = "dropped"
                self.undo()
            self._close(save)

    def undo(self) -> None:
        super().rollback()

    def _close(self, save: Save) -> None:
        self.save, self._points, save.connection = None, 0, None
        if save.first_change and (held := time.monotonic() - save.first_change) > HELD_LONG:
            log.warning("a message held the database: slow work belongs before its first change",
                        extra={"seconds": round(held, 1)})  # fmt: skip

    # ---- what the stores use -------------------------------------------------------------------
    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        return self._in_turn(super().execute, sql, parameters)

    def executemany(self, sql: str, parameters: Any, /) -> sqlite3.Cursor:
        return self._in_turn(super().executemany, sql, parameters)

    def _in_turn(self, call: Any, *args: Any) -> sqlite3.Cursor:
        save = self.save
        if save is None:
            return call(*args)
        with save.turn:
            if save.dropped():
                raise GivenUp
            try:
                cursor = call(*args)
            finally:
                if save.dropped():  # while this one ran
                    self.undo()
            if save.dropped():
                raise GivenUp
            if self.in_transaction and not save.first_change:
                save.first_change = time.monotonic()
            return cursor

    def commit(self) -> None:
        if self.save is None:
            super().commit()

    def __enter__(self) -> OneSave:
        """`with db:` inside a save: a part of it that is kept or undone on its own."""
        if self.save is not None:
            if not self.in_transaction:
                self.execute("BEGIN IMMEDIATE")
            self._points += 1
            self.execute(f"SAVEPOINT part_{self._points}")
        return self

    def __exit__(self, kind: Any, value: Any, trace: Any) -> Literal[False]:
        if self.save is None:
            if kind is None:
                super().commit()
            else:
                super().rollback()
            return False
        point, self._points = f"part_{self._points}", self._points - 1
        if kind is not None:
            self.execute(f"ROLLBACK TO {point}")
        self.execute(f"RELEASE {point}")
        return False


def urgent(alerts: Sequence[dict]) -> list[dict]:
    """Of the alerts raised in a dropped save, those that are kept all the same: a child may be in
    danger, whatever became of the answer."""
    return [a for a in alerts if a["level"] == "bad"]
