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
from datetime import UTC, datetime, timedelta

from shalamar import urdu
from shalamar_paediatrics.description import PROGRAMME as PAEDIATRIC

URGENCY = {"green": 0, "yellow": 1, "pink": 2}


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def plan(engine, result) -> tuple[int, list[dict]] | None:
    """(days until the check-in, questions) for this outcome, or None."""
    block = engine.rules.get("checkins")
    if not block or result.colour == "pink":
        return None
    by = block.get("by_classification", {})
    days, questions, seen = [], [], set()
    for finding in result.findings:
        entry = by.get(finding.name)
        if entry is None:
            continue
        if entry.get("days"):
            days.append(entry["days"])
        for q in entry.get("questions", []):
            if q["key"] not in seen:
                seen.add(q["key"])
                questions.append(q)
    if not days:
        # The booklet gives no follow-up time for this outcome: 72 hours.
        days = [block["default"]["days"]]
    if not questions:
        questions = list(block["default"]["questions"])
    # The earliest time listed for the child's problems (IMNCI p.29), but
    # within Shalamar's 72 hours.
    return min(min(days), block.get("max_days", 3)), list(block.get("general", [])) + questions


def planned_visits(engine, result) -> list[int]:
    """Days of the booklet's planned check-ups (visit: always) for this
    outcome - told to the family even if the child is better."""
    if result.colour == "pink":
        return []
    by = engine.rules.get("checkins", {}).get("by_classification", {})
    return sorted({by[f.name]["days"] for f in result.findings if by.get(f.name, {}).get("visit") == "always"})


def days_text(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"


def score(questions: list[dict], answers: dict) -> str:
    """The urgency the answers point to. Not sure counts as not improved: seen today, or what
    the question says (`if_unsure`: a danger sign's is emergency). A check-in never lowers
    urgency below home care."""
    level = "green"
    for q in questions:
        if q["key"] not in answers:
            continue
        a = answers[q["key"]]
        if a is None:
            got = q.get("if_unsure", "yellow")
        else:
            improved = (a is True and q["improved_if"] == "yes") or (a is False and q["improved_if"] == "no")
            got = "green" if improved else q["if_not"]
        if URGENCY[got] > URGENCY[level]:
            level = got
    return level


def run_due(store, conv, channel: str, deliver, *, now: datetime | None = None, template=None, lock=None) -> list[str]:
    """Send every check-in that has fallen due on this channel.

    `deliver(sender_id, start)` starts a check-in and sends what `start` gives, saved together. `template`
    (WhatsApp only) is `send(sender_id, child_name)` for a Meta-approved
    template, or None. Returns what was done, for the log."""
    if conv.paused():
        return []  # paused for everyone: check-ins wait until it is back on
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
        store.update_checkin(c["id"], status="unanswered", note=f"no reply within {hours} hours")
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


def _run_one(store, conv, channel, deliver, template, c, now) -> str | None:
    """One due check-in: sent, waiting, or a call for staff. Returns what was done, for the log."""
    child = store.get_child(c["child_id"])
    name = child.label if child else "your child"
    if store.consent(c["sender_id"], PAEDIATRIC) == "withdrawn":
        store.update_checkin(c["id"], status="cancelled", note="withdrawn from the study")
        return f"{c['id']} cancelled: withdrawn from the study"
    if conv.stopped(channel, c["sender_id"]):
        store.update_checkin(c["id"], status="staff_call", note="chatbot stopped by staff")
        _alert(store, conv, c, "Check-in due: phone the family (chatbot stopped)")
        return f"{c['id']} staff_call (stopped)"
    if _busy(store, conv, channel, c["sender_id"], now):
        # Mid-check, in a chat with a doctor, or answering another check-in: starting this one
        # now would replace the question they are answering. It stays
        # due and goes at the next round once they have finished.
        return f"{c['id']} waiting (family busy)"
    last = store.last_inbound(channel, c["sender_id"])
    window_open = channel != "whatsapp" or (last and now - _parse(last) < timedelta(hours=24))
    if window_open:

        def start():
            return urdu.for_family(store, c["sender_id"], conv.start_checkin(c))

        if deliver(c["sender_id"], start) is False:
            # Not delivered (staff are alerted by the sender): a call, not a sent check-in.
            store.update_checkin(c["id"], status="staff_call", note="could not be delivered")
            # The family is not left answering a check-in they never received.
            store.save_conversation(channel, c["sender_id"], stage="done", pending=None)
            return f"{c['id']} not delivered"
        return f"{c['id']} sent"
    elif template is not None:
        try:
            template(c["sender_id"], name)
        except Exception as exc:
            store.update_checkin(c["id"], status="staff_call", note=f"template failed: {exc}"[:200])
            _alert(store, conv, c, "Check-in could not be sent: phone the family")
            return f"{c['id']} staff_call (template failed)"
        conv.await_checkin(c)
        return f"{c['id']} template sent"
    else:
        store.update_checkin(
            c["id"],
            status="staff_call",
            note="more than 24 hours since the family's last message, and no "
            "approved WhatsApp template: phone the family",
        )
        _alert(store, conv, c, "Check-in could not be sent: phone the family")
        store.audit(
            "checkin_staff_call",
            channel=channel,
            sender_id=c["sender_id"],
            child_id=c["child_id"],
            detail=c["assessment_id"],
        )
        return f"{c['id']} staff_call (no template)"


def _busy(store, conv, channel: str, sender_id: str, now: datetime) -> bool:
    """Whether the family is in the middle of something a check-in must not replace: a doctor's
    chat, a check under way, or another check-in. A check left untouched for longer than the
    rulebook's `ask_after_hours` (another check-in: `no_reply_hours`) no longer counts, so a
    family who walked away mid-check still gets their check-in."""
    if hasattr(store, "doctor_active") and store.doctor_active(channel, sender_id):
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


def _alert(store, conv, c, title: str) -> None:
    if hasattr(store, "add_alert"):
        store.add_alert(
            "checkin",
            title,
            level="warn",
            detail=conv._who(c["sender_id"], c["child_id"]),
            case_ref=c["assessment_id"],
            subject=c["child_id"],
            sender_id=c["sender_id"],
            key=f"checkin_problem:{c['id']}",
            programme=PAEDIATRIC,
        )
