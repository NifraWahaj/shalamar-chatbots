"""
Before and after an update: families in the middle of a check finish it first, and nobody starts a new
one (docs/installation-guide.md, section 8).

    python tools/update.py prepare                # stop new checks, wait up to 30 minutes
    python tools/update.py prepare --wait 60      # wait longer
    python tools/update.py finish                 # new checks again, once the update is in

`prepare` pauses every chatbot, as Chatbot Availability on the staff pages does, except that a family in
the middle of a check may finish it. Anyone else who writes is told that the chatbot is not
available, and is told again when it is back. It ends when no family is in a check or the time is
up; the pause stays on, through the update, until `finish`. A family that has not answered for 30
minutes is not waited for: it carries on after the update, or starts again if the questions changed.
"""

from __future__ import annotations

import argparse
import sys
import time

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import settings, staff_actions
from shalamar.store import PlatformStore

BY = "Server update"
WAIT = 30  # minutes, unless told otherwise
QUIET = 30  # minutes without an answer before a family is no longer waited for
LOOK_EVERY = 15  # seconds


def _families(n: int) -> str:
    return "1 family is" if n == 1 else f"{n} families are"


def _ours(store) -> dict | None:
    """The pause `prepare` made, if it is still on."""
    pause = store.paused()
    return pause if pause and pause["finishing"] else None


def prepare(store, wait: float) -> int:
    pause = store.paused()
    if pause and not pause["finishing"]:
        print(f"The chatbots are already paused, by {pause['by']}. No family is being answered: go on with the update.")
        return 0
    if not pause:
        staff_actions.pause_everyone(store, "maintenance", BY, finishing=True)
        print("New checks have stopped. Families in the middle of a check can finish it.")
    until = time.monotonic() + wait * 60
    told = None
    while left := len(store.in_a_check(QUIET)):
        if time.monotonic() >= until:
            print(
                f"Time is up: {_families(left)} still in a check. Go on with the update, or run this again to wait longer."
            )
            return 0
        if left != told:
            print(f"{_families(left)} still in a check. Waiting.", flush=True)
            told = left
        time.sleep(LOOK_EVERY)
        if not _ours(store):
            print("The pause was ended on the staff pages. Do not update: run this again first.")
            return 1
    print("No family is in a check. Go on with the update.")
    return 0


def finish(store) -> int:
    if not _ours(store):
        pause = store.paused()
        print(
            f"The chatbots are paused by {pause['by']}: turn them back on in Chatbot Availability."
            if pause
            else "The chatbots are not paused."
        )
        return 1 if pause else 0
    told = staff_actions.resume_everyone(store, BY)["told"]
    print(f"The chatbots are back on. Families told: {told}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Before and after an update.")
    commands = parser.add_subparsers(dest="command", required=True)
    before = commands.add_parser("prepare", help="stop new checks and let families finish theirs")
    before.add_argument("--wait", type=float, default=WAIT, metavar="MINUTES", help=f"how long (default {WAIT})")
    commands.add_parser("finish", help="let families start new checks again")
    args = parser.parse_args(argv)
    store = PlatformStore(settings.get().triage_db)
    return prepare(store, args.wait) if args.command == "prepare" else finish(store)


if __name__ == "__main__":
    sys.exit(main())
