"""Which chatbots are working: kept by the WhatsApp service, which runs them, and read by the staff
pages, which are another process (System status, src/shalamar/api_v2.py).

A chatbot has a problem from when it fails until it next does the same thing well: it did not start,
it could not answer a family, or its check-ins and reminders fail one time after another. The service
writes these to a small file beside the database, with chatbots' names and times only: no family, no
message, no technical detail (that is in the alert and the log).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from shalamar.plug import Description, LeftOut

log = logging.getLogger(__name__)
FILE = "chatbots.json"

START, ANSWER, ROUND = "start", "answer", "round"
# What System status says of each, the most serious first.
SAYS = {
    START: "Did not start, so families cannot use it.",
    ANSWER: "Could not answer the last family who wrote.",
    ROUND: "Its check-ins and reminders are failing, so families may not get them.",
}
SERVICE_DOWN = "The WhatsApp service is not running."


def _stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class BotStates:
    """The WhatsApp service's own record, in memory until `publish` names the file to keep it in."""

    def __init__(self, left_out: Iterable[LeftOut] = (), now: Callable[[], str] = _stamp) -> None:
        self._now, self._lock = now, threading.Lock()
        self._path: Path | None = None
        self._left = [
            {
                "programme": gone.description.programme if gone.description else "",
                "name": gone.description.name if gone.description else gone.module,
                "since": now(),
            }
            for gone in left_out
        ]
        self._problems: dict[str, dict[str, str]] = {}  # programme: {what: since}

    def publish(self, path: Path) -> None:
        """Keep it in this file from now on, replacing what an earlier run of the service left."""
        with self._lock:
            self._path = path
            self._write()

    def failed(self, programme: str, what: str) -> None:
        with self._lock:
            mine = self._problems.setdefault(programme, {})
            if what not in mine:
                mine[what] = self._now()
                self._write()

    def worked(self, programme: str, what: str) -> None:
        with self._lock:
            if self._problems.get(programme, {}).pop(what, None):
                self._write()

    def _write(self) -> None:
        """Never stops an answer: a file that cannot be written is logged."""
        if self._path is None:
            return
        try:
            fresh = self._path.with_suffix(".tmp")
            fresh.write_text(json.dumps({"left_out": self._left, "problems": self._problems}), encoding="utf-8")
            fresh.replace(self._path)  # whole or not at all, for whoever is reading it
        except OSError:
            log.exception("the chatbots' states could not be written")


def shown(path: Path, described: Iterable[Description], paused: Iterable[str], *, service_up: bool) -> list[dict]:
    """Every listed chatbot for System status: working, paused, or with a problem (what, since when)."""
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        left, problems = list(kept["left_out"]), dict(kept["problems"])
    except (OSError, ValueError, KeyError, TypeError):
        left, problems = [], {}  # the service has not written it yet
    off, not_started = set(paused), {one["programme"]: one["since"] for one in left if one["programme"]}

    def state(programme: str) -> tuple[str, str, str | None]:
        if not service_up:
            return "problem", SERVICE_DOWN, None
        if programme in not_started:
            return "problem", SAYS[START], not_started[programme]
        if programme in off:
            return "paused", "", None
        mine = problems.get(programme) or {}
        for what, says in SAYS.items():  # "round:due" and "round:reminders" are both a round
            if since := [at for key, at in mine.items() if key.split(":")[0] == what]:
                return "problem", says, min(since)
        return "working", "", None

    rows = [(d.programme, d.name, *state(d.programme)) for d in described]
    known = {programme for programme, *_ in rows}
    # One whose description could not be read, by the name of its module.
    rows += [
        (one["programme"], one["name"], "problem", SAYS[START], one["since"])
        for one in left
        if one["programme"] not in known
    ]
    return [dict(zip(("programme", "name", "state", "detail", "since"), row, strict=True)) for row in rows]
