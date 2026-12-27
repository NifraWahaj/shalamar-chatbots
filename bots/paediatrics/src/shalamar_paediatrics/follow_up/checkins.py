"""
Check-ins: after a home-care or seen-today outcome, the assistant checks
back on the child.

When, and what to ask, come from the rulebook (`checkins:`): the booklet's
follow-up interval for each classification, capped at 72 hours, and its
follow-up questions (pp.21-22) reworded for a parent. A check-in can only
keep or raise urgency.

Sending is a background job in each server (`run_due`). WhatsApp allows a
free message only within 24 hours of the family's last message; after that
it needs a Meta-approved template. With no template configured the check-in
is put on the staff call list instead - never silently dropped.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from shalamar import translation
from shalamar.replies import Reply
from shalamar_paediatrics.description import PROGRAMME as PAEDIATRIC
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import PaediatricStore
from shalamar_paediatrics.words import say


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


# A check-in as the store gives it.
Checkin = dict[str, Any]
# Starts a check-in and sends what it gives, saved together; False when it did not go.
Deliver = Callable[[str, Callable[[], list[Reply]]], bool]
# Sends a template Meta has approved: (sender_id, child_name).
Template = Callable[[str, str], Any]


class Conversation(Protocol):
    """What this needs of the conversation (conversation/flow.py), which is above it."""

    @property
    def engine(self) -> Engine: ...
    def stopped(self, channel: str, sender_id: str) -> dict[str, Any] | None: ...
    def start_checkin(self, due: dict[str, Any]) -> list[Reply]: ...
    def await_checkin(self, due: dict[str, Any]) -> None: ...
    def turn(self, channel: str, sender_id: str) -> Any: ...


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def run_due(
    store: PaediatricStore,
    conv: Conversation,
    channel: str,
    deliver: Deliver,
    *,
    now: datetime | None = None,
    template: Template | None = None,
    lock: Callable[[str], AbstractContextManager[Any]] | None = None,
) -> list[str]:
    """Send every check-in that has fallen due on this channel.

    `deliver(sender_id, start)` starts a check-in and sends what `start` gives, saved together. `template`
    (WhatsApp only) is `send(sender_id, child_name)` for a Meta-approved
    template, or None. Returns what was done, for the log."""
    now = now or datetime.now(UTC)
    block = conv.engine.rules.get("checkins", {})
    done = []
    for c in store.due_checkins(channel, _iso(now)):
        # `lock(sender_id)` (WhatsApp: the family's own lock) is held from the busy check to
        # the check-in's first message, so a message from the family cannot start a check in
        # between and then have it replaced.
        with lock(c["sender_id"]) if lock else contextlib.nullcontext():
            # Read again: while this waited for the family, a newer check may have cancelled it.
            due = store.get_checkin(c["id"])
            if not due or due["status"] != "scheduled" or due["due_at"] > _iso(now):
                continue
            line = _run_one(store, conv, channel, deliver, template, due, now)
        if line:
            done.append(line)

    hours = block.get("no_reply_hours", 24)
    for c in store.stale_checkins(_iso(now - timedelta(hours=hours))):
        if not store.checkin_unanswered(c["id"], f"no reply within {hours} hours"):
            continue  # answered at this very moment
        _alert(store, conv, c, "Check-in not answered")
        store.audit(
            "checkin_unanswered",
            channel=c["channel"],
            sender_id=c["sender_id"],
            child_id=c["child_id"],
            detail=c["assessment_id"],
        )
        done.append(f"{c['id']} unanswered")
    return done


def _run_one(
    store: PaediatricStore,
    conv: Conversation,
    channel: str,
    deliver: Deliver,
    template: Template | None,
    c: Checkin,
    now: datetime,
) -> str | None:
    """One due check-in: sent, waiting, or a call for staff. Returns what was done, for the log."""
    if store.consent(c["sender_id"], PAEDIATRIC) == "withdrawn":
        store.update_checkin(c["id"], status="cancelled", note="withdrawn from the study")
        return f"{c['id']} cancelled: withdrawn from the study"
    if conv.stopped(channel, c["sender_id"]):
        _call(store, conv, c, "chatbot stopped by staff", "Check-in due: phone the family (chatbot stopped)")
        return f"{c['id']} staff_call (stopped)"
    if _busy(store, conv, channel, c["sender_id"], now):
        # Mid-check, in a chat with a doctor, or answering another check-in: starting this one
        # now would replace the question they are answering. It stays
        # due and goes at the next round once they have finished.
        return f"{c['id']} waiting (family busy)"
    last = store.last_inbound(channel, c["sender_id"])
    if channel != "whatsapp" or (last and now - _parse(last) < timedelta(hours=24)):
        return _send(store, conv, channel, deliver, c)
    if template is not None:
        return _send_template(store, conv, template, c)
    note = "more than 24 hours since the family's last message, and no approved WhatsApp template: phone the family"
    _call(store, conv, c, note, "Check-in could not be sent: phone the family")
    store.audit(
        "checkin_staff_call",
        channel=channel,
        sender_id=c["sender_id"],
        child_id=c["child_id"],
        detail=c["assessment_id"],
    )
    return f"{c['id']} staff_call (no template)"


def _send(store: PaediatricStore, conv: Conversation, channel: str, deliver: Deliver, c: Checkin) -> str:
    def start() -> list[Reply]:
        return translation.for_family(store, c["sender_id"], conv.start_checkin(c))

    if deliver(c["sender_id"], start) is False:
        # Not delivered (staff are alerted by the sender): a call, not a sent check-in.
        store.update_checkin(c["id"], status="staff_call", note="could not be delivered")
        # The family is not left answering a check-in they never received.
        store.save_conversation(channel, c["sender_id"], stage="done", pending=None)
        return f"{c['id']} not delivered"
    return f"{c['id']} sent"


def _send_template(store: PaediatricStore, conv: Conversation, template: Template, c: Checkin) -> str:
    """More than 24 hours since the family wrote: only a template Meta has approved may be sent."""
    child = store.get_child(c["child_id"])
    try:
        template(c["sender_id"], child.label if child else say("child.unnamed"))
    except Exception as exc:
        _call(store, conv, c, f"template failed: {exc}"[:200], "Check-in could not be sent: phone the family")
        return f"{c['id']} staff_call (template failed)"
    conv.await_checkin(c)
    return f"{c['id']} template sent"


def _call(store: PaediatricStore, conv: Conversation, c: Checkin, note: str, title: str) -> None:
    """The check-in needs a person: staff are to phone the family."""
    store.update_checkin(c["id"], status="staff_call", note=note)
    _alert(store, conv, c, title)


def _busy(store: PaediatricStore, conv: Conversation, channel: str, sender_id: str, now: datetime) -> bool:
    """Whether the family is in the middle of something a check-in must not replace: a doctor's
    chat, a check under way, or another check-in. A check left untouched for longer than the
    rulebook's `ask_after_hours` (another check-in: `no_reply_hours`) no longer counts, so a
    family who walked away mid-check still gets their check-in."""
    if store.doctor_active(channel, sender_id):
        return True
    state = store.get_conversation(channel, sender_id)
    if not state or state.get("stage") in (None, "done"):
        return False
    rules = conv.engine.rules
    if state["stage"] in ("checkin", "checkin_wait"):
        hours = rules.get("checkins", {}).get("no_reply_hours", 24)
    else:
        hours = rules.get("conversation", {}).get("ask_after_hours", 6)
    stamp = state.get("updated_at")
    if not stamp:
        return False
    try:
        last = _parse(stamp)
    except ValueError:
        return False
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    return now - last < timedelta(hours=hours)


def _alert(store: PaediatricStore, conv: Conversation, c: Checkin, title: str) -> None:
    store.add_alert(
        "checkin",
        title,
        level="warn",
        detail=conv.turn(c["channel"], c["sender_id"]).who(c["child_id"]),
        case_ref=c["assessment_id"],
        subject=c["child_id"],
        sender_id=c["sender_id"],
        key=f"checkin_problem:{c['id']}",
        programme=PAEDIATRIC,
    )
