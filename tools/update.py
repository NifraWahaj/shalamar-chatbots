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
minutes is not waited for.

Before it ends, `prepare` tells every family still in a check, those it did not wait for included
(up to 6 hours since they last wrote), that the chatbot is being updated and what to do in an emergency:
once the services stop, nobody is answered. The WhatsApp service sends it, so `prepare` waits until it
has. Staff are alerted to phone a family it could not be sent to. After the update such a family carries
on with its check, or starts again if the questions changed.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import settings, signup, staff_actions
from shalamar.announcements import WINDOW
from shalamar.router import alert_programmes
from shalamar.store import PlatformStore
from shalamar.store.messages import IN_A_CHECK

BY = "Server update"
WAIT = 30  # minutes, unless told otherwise
QUIET = 30  # minutes without an answer before a family is no longer waited for
LOOK_EVERY = 15  # seconds
CHANNEL = "whatsapp"
UPDATING = signup.WORDS["availability"]["updating"]
SENDING_EVERY = 2  # seconds between looks at what is still to be sent
STUCK = 60  # looks with nothing sent (2 minutes) before the rest is taken back
ENDED = "The pause was ended on the staff pages. Do not update: run this again first."
SETTLE = 5  # seconds for WhatsApp to report a message it could not deliver


def _families(n: int) -> str:
    return "1 family is" if n == 1 else f"{n} families are"


def _ours(store) -> dict | None:
    """The pause `prepare` made, if it is still on."""
    pause = store.paused()
    return pause if pause and pause["finishing"] else None


def _to_tell(store, since: str) -> list[tuple[str, str]]:
    """The families still in a check, each number with its chatbot: not one told already in this pause,
    nor one whose chatbot is off for it (stopped by staff, withdrawn, its access switched off)."""
    told = {n["sender_id"] for n in store.notices("update", since)}
    out = []
    for phone in sorted(store.in_a_check(IN_A_CHECK) - told):
        bot = store.route(phone)["bot"]
        home, enrolment = store.family_of(CHANNEL, phone), store.enrolment(phone)
        off = (home and store.held(home, bot)) or (enrolment and not enrolment.get("enabled"))
        if not off and store.consent(phone, bot) != "withdrawn":
            out.append((phone, bot))
    return out


def _not_told(store, phone: str, bot: str, why: str, since: str) -> None:
    """Shown on the family's case, and its staff asked to phone."""
    store.log_not_sent(CHANNEL, phone, UPDATING, why, case_ref=store.case_now(CHANNEL, phone, bot), programme=bot)
    alert_programmes(
        store,
        [bot],
        "send_failed",
        "A WhatsApp message could not be delivered",
        level="bad",
        detail=f"...{phone[-4:]}: not told about the update ({why}). Phone the family.",
        sender_id=phone,
        key=f"update_not_told:{phone}:{since}",
    )


def tell_unfinished(store, since: str) -> None:
    """Tell the families still in a check that the chatbot is about to stop, and wait until it is sent.
    `since`: the pause it is for."""
    before, waiting, told, failed = store.last_audit_id(), {}, [], 0
    for phone, bot in _to_tell(store, since):
        last = store.last_inbound(CHANNEL, phone)
        if not last or datetime.now(UTC) - datetime.fromisoformat(last) >= WINDOW:
            _not_told(store, phone, bot, "over 24 hours since their last message", since)
            failed += 1
            continue
        store.record_notice("update", since, CHANNEL, phone, bot)  # told when it is back on
        waiting[store.queue_out(CHANNEL, phone, UPDATING)] = (phone, bot)
    if waiting:
        print(f"Telling families still in a check about the update: {len(waiting)}.", flush=True)
    looks = 0
    while waiting and looks < STUCK:
        time.sleep(SENDING_EVERY)
        looks += 1
        left = {row["id"] for row in store.outbox_waiting(CHANNEL)}
        for row_id in [r for r in waiting if r not in left]:
            phone, bot = waiting.pop(row_id)
            store.log_message(CHANNEL, phone, "out", kind="note", text=UPDATING, data={"notice": True},
                              case_ref=store.case_now(CHANNEL, phone, bot), programme=bot)  # fmt: skip
            told.append(phone)
            looks = 0
    for row_id, (phone, bot) in waiting.items():
        # Never left to be sent after the update, when it would be wrong.
        if not store.outbox_withdraw(row_id):  # it went just now
            told.append(phone)
            continue
        for notice in store.notices("update", since):
            if notice["sender_id"] == phone:
                store.clear_notice(notice)
        _not_told(store, phone, bot, "the WhatsApp service did not send it", since)
        failed += 1
    if told:
        time.sleep(SETTLE)
        refused = [p for p in told if store.failed_since(before, CHANNEL, p)]  # staff are alerted already
        failed += len(refused)
        print(f"Families told: {len(told) - len(refused)}.")
    if failed:
        print(f"Families NOT told: {failed}. Staff have an alert to phone each one.")


def prepare(store, wait: float) -> int:
    pause = store.paused()
    if pause and not pause["finishing"]:
        tell_unfinished(store, pause["at"])
        print(f"The chatbots are already paused, by {pause['by']}. No family is being answered: go on with the update.")
        return 0
    if not pause:
        pause = staff_actions.pause_everyone(store, "maintenance", BY, finishing=True)["paused"]["paused"]
        print("New checks have stopped. Families in the middle of a check can finish it.")
    until = time.monotonic() + wait * 60
    told = None
    while left := len(store.in_a_check(QUIET)):
        if time.monotonic() >= until:
            print(f"Time is up: {_families(left)} still in a check.")
            break
        if left != told:
            print(f"{_families(left)} still in a check. Waiting.", flush=True)
            told = left
        time.sleep(LOOK_EVERY)
        if not _ours(store):
            print(ENDED)
            return 1
    else:
        print("No family is left to wait for.")
    tell_unfinished(store, pause["at"])
    if not _ours(store):
        print(ENDED)
        return 1
    print("Go on with the update now.")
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
