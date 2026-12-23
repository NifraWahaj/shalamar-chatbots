"""What staff do to any programme's case, and the chatbot as a whole (platform, step 6a): stop the
chatbot for a family and send one of its agreed messages, resume it, talk to the family as a doctor,
pause it for every family, and the alerts list. Each acts on where the family is (`reach`:
household, channel, number) with the case's chatbot's own words (its description).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC
from typing import Any

from shalamar.signup import WORDS

_AVAILABILITY = WORDS["availability"]  # knowledge/platform.yaml
# The chatbot and the case a number's family is on now (cases.case_of: the number, and the chatbot
# to ask or None for the one it is talking to), for the messages it is sent.
CaseOf = Callable[[str, str | None], tuple[str, str | None]] | None


def who(channel: str, sender: str) -> str:
    """The family's number by its last four digits only - enough to tell
    them apart, not to identify anyone. The channel is not shown: families
    use WhatsApp."""
    digits = "".join(ch for ch in sender if ch.isdigit())
    return "•••" + digits[-4:] if len(digits) >= 9 else ""


# The actions staff take on any programme's case (src/shalamar/cases.py): stop the chatbot for a
# family and send one of its agreed messages, resume it, and the doctor's chat below. Each acts on
# where the family is (`reach`: household, channel, number) with the case's chatbot's own words
# (its description). `case` is the case; a paediatric case's messages are shown in its chat.


def _log_ref(case) -> str | None:
    """The case a message to the family is kept under in the message log, for a chatbot whose case
    page is made from it (`Case.logged`: the paediatric chatbot's); none for another."""
    return case.ref if case.logged else None


def _named(case) -> str:
    """How a case is named in the Audit Log's own entries: a logged case by its own id, as
    before; another by its case number."""
    return _log_ref(case) or case.number


def stop(store, case, reach, described, message_id: str | None, by: str = "admin") -> dict:
    """Stop the assistant for this family, optionally sending one of the
    agreed staff messages. The family's later messages are kept, not answered."""
    if reach is None:
        return {"error": "no such assessment"}
    if not described.stopped_line:
        return {"error": "This chatbot cannot be stopped for one family."}
    household, channel, sender = reach
    text = None
    if message_id:
        text = next((m["text"] for m in described.staff_messages if m["id"] == message_id), None)
        if text is None:
            return {"error": "unknown message"}
        if not channel:
            return {"error": "no channel to reach this family on"}
    store.hold(household, by=by, note=message_id or "")
    # The family is told at once, politely, that the chatbot is not available to them,
    # never left with silence. Once per stop.
    notice = None
    if channel and store.record_notice("family", store.held(household)["at"], channel, sender):
        notice = described.stopped_line
        _tell(store, channel, sender, notice, case.programme, _log_ref(case))
    if text:
        store.queue_out(channel, sender, text)
        store.log_message(
            channel,
            sender,
            "out",
            kind="staff",
            text=text,
            data={"by": by},
            case_ref=_log_ref(case),
            programme=case.programme,
        )
        store.mark_seen(household)
    store.audit(
        "staff_stopped",
        channel=channel or "",
        sender_id=sender or "",
        detail=f"{_named(case)} by {by}" + (f" sent {message_id}" if text else " silently"),
        actor=by,
    )
    return {"ok": True, "sent": text, "notice": notice}


def _tell(store, channel: str, sender: str, text: str, programme: str, case_ref: str | None) -> None:
    """A chatbot notice (not available / available again), sent the way staff messages
    are and shown in the chat as the chatbot's."""
    store.queue_out(channel, sender, text)
    store.log_message(channel, sender, "out", kind="note", text=text, data={"notice": True}, case_ref=case_ref,
                      programme=programme)  # fmt: skip


def send(store, case, reach, described, message_id: str, by: str = "admin") -> dict:
    """One of the agreed staff messages, to a family already stopped."""
    if reach is None:
        return {"error": "no such assessment"}
    household, channel, sender = reach
    text = next((m["text"] for m in described.staff_messages if m["id"] == message_id), None)
    if text is None:
        return {"error": "unknown message"}
    if not channel:
        return {"error": "no channel to reach this family on"}
    if not store.held(household):
        store.hold(household, by=by, note=message_id)
    store.queue_out(channel, sender, text)
    store.log_message(
        channel,
        sender,
        "out",
        kind="staff",
        text=text,
        data={"by": by},
        case_ref=_log_ref(case),
        programme=case.programme,
    )
    store.mark_seen(household)
    store.audit(
        "staff_message", channel=channel, sender_id=sender, detail=f"{_named(case)} {message_id} by {by}", actor=by
    )
    return {"ok": True, "sent": text}


def withdraw(store, case, reach, by: str, withdrawn: Callable[[list[str]], Any] | None = None) -> dict:
    """The family asked Shalamar to stop taking part in this programme's study: every number of
    theirs is withdrawn from it. The platform sends them nothing more for it (router.Outbox), its
    chatbot is told (`withdrawn(numbers)`: its own check-ins and reminders are cancelled, and they
    are left out of its study export from now on), and the Audit Log records it. What they said
    before is kept; removing it is a separate request (numbers.remove_family). If they write
    again, the chatbot asks its consent again, as for anyone who has not agreed."""
    if reach is None:
        return {"error": "no such assessment"}
    household, channel, sender = reach
    contact = store.household_contact(household)
    numbers = list(dict.fromkeys([p["phone"] for p in store.family_phones(household)]
                                 + ([contact[1]] if contact else []) + ([sender] if sender else [])))  # fmt: skip
    if not numbers:
        return {"error": "no number to withdraw for this family"}
    for number in numbers:
        store.set_consent(number, case.programme, "withdrawn")
    failed: Exception | None = None
    if withdrawn is not None:
        try:
            withdrawn(numbers)
        except Exception as exc:  # the withdrawal stands: it is recorded, then the error is raised
            failed = exc
    detail = f"{_named(case)} by {by}"
    if failed is not None:
        detail += "; the chatbot's own clean-up (its check-ins and reminders) failed"
    store.audit("study_withdrawn", channel=channel or "", sender_id=numbers[0], detail=detail, actor=by)
    if failed is not None:
        raise failed
    return {"ok": True}


def resume(store, case, reach, described, by: str = "admin", case_of: CaseOf = None) -> dict:
    """The chatbot answers the family again. Every number that was told it was not available is
    told it is again, the message kept under the case it is on now with that chatbot (`case_of`)."""
    if reach is None:
        return {"error": "no such assessment"}
    household, channel, sender = reach
    hold = store.held(household)
    store.release(household)
    # Every number that was told it is not available is told, once, that it is again.
    if hold and described.resumed_line:
        for n in store.notices("family", hold["at"]):
            _tell(
                store,
                n["channel"],
                n["sender_id"],
                described.resumed_line,
                case.programme,
                (case_of(n["sender_id"], case.programme)[1] if case_of else None) or _log_ref(case),
            )
            store.clear_notices("family", hold["at"], n["channel"], [n["sender_id"]])
    store.audit(
        "staff_resumed", channel=channel or "", sender_id=sender or "", detail=f"{_named(case)} by {by}", actor=by
    )
    return {"ok": True}


# ----------------------------------------------------------------------
# The chatbot paused for every family at once (System status), e.g. for server
# maintenance, a problem found in the clinical rules, or the pilot paused. Families
# who write are told once it is not available; emergencies are still answered.
# ----------------------------------------------------------------------


MAX_PAUSE_NOTE = 300


def pause_everyone(store, reason: str, by: str, note: str = "") -> dict:
    reasons = {r["id"]: r for r in _AVAILABILITY["pause_reasons"]}
    note = " ".join((note or "").split())
    if reason not in reasons:
        return {"error": "Choose a reason."}
    if reasons[reason].get("needs_note") and not note:
        return {"error": "Say why the chatbot is being paused."}
    if len(note) > MAX_PAUSE_NOTE:
        return {"error": f"Keep the note under {MAX_PAUSE_NOTE} characters."}
    if store.paused_all():
        return {"error": "The chatbot is already paused for everyone."}
    store.pause_all(by=by, reason=reason, note=note)
    why = reasons[reason]["label"] + (f" ({note})" if note else "")
    store.audit("paused_all", detail=f"{why} by {by}", actor=by)
    return {"ok": True, "paused": pause_state(store)}


def resume_everyone(store, by: str, case_of: CaseOf = None) -> dict:
    """Back on for every family: each one told while it was paused is told it is again, the message
    kept under the case it is on now with the chatbot it is talking to (`case_of`)."""
    was = store.resume_all()
    if was is None:
        return {"error": "The chatbot is not paused."}
    told = store.notices("all", was["at"])
    for n in told:
        _tell(
            store,
            n["channel"],
            n["sender_id"],
            _AVAILABILITY["resumed_all"],
            *(case_of(n["sender_id"], None) if case_of else ("", None)),
        )
        store.clear_notices("all", was["at"], n["channel"], [n["sender_id"]])
    store.audit("resumed_all", detail=f"by {by}, {len(told)} famil{'y' if len(told) == 1 else 'ies'} told", actor=by)
    return {"ok": True, "told": len(told)}


def pause_state(store) -> dict:
    """For System status: whether it is paused, since when, by whom and why."""
    reasons = [{"needs_note": False, **r} for r in _AVAILABILITY["pause_reasons"]]
    p = store.paused_all()
    if p:
        label = next((r["label"] for r in reasons if r["id"] == p["reason"]), p["reason"])
        p = {**p, "reason_label": label, "wrote": len(store.notices("all", p["at"]))}
    return {"paused": p, "reasons": reasons}


# ----------------------------------------------------------------------
# A doctor talking to a family directly (free text). Unlike Stop, the chatbot
# keeps running: the family's replies to the doctor go to the doctor, and
# answers to the chatbot's own questions still go to the chatbot.
# ----------------------------------------------------------------------

DOCTOR_MINUTES = 15
MAX_DOCTOR_TEXT = 1000


def doctor_message(store, case, reach, text: str, by: str) -> dict:
    from datetime import datetime, timedelta

    text = (text or "").strip()
    if not text:
        return {"error": "Type a message first."}
    if len(text) > MAX_DOCTOR_TEXT:
        return {"error": f"Please keep it under {MAX_DOCTOR_TEXT} characters."}
    if reach is None:
        return {"error": "no such assessment"}
    _household, channel, sender = reach
    if not channel:
        return {"error": "no channel to reach this family on"}
    if channel == "whatsapp":
        last = store.last_inbound(channel, sender)
        now = datetime.now(UTC)
        if not last or now - datetime.fromisoformat(last) > timedelta(hours=24):
            return {
                "error": "The family last wrote more than 24 hours ago. WhatsApp only allows an "
                "approved template then, so please phone them."
            }
    # Never the staff member's name (families would otherwise ask for that doctor).
    # Staff still see who sent it, on the case and in the audit log.
    urdu_family = getattr(store, "family_language", lambda *_: None)(sender) == "ur"
    shown = f"{'شالامار ہسپتال' if urdu_family else 'Shalamar Hospital'}: {text}"
    store.queue_out(channel, sender, shown)
    store.log_message(
        channel,
        sender,
        "out",
        kind="doctor",
        text=shown,
        data={"by": by},
        case_ref=_log_ref(case),
        programme=case.programme,
    )
    until = (datetime.now(UTC) + timedelta(minutes=DOCTOR_MINUTES)).isoformat(timespec="seconds")
    store.set_doctor(channel, sender, by, until)
    store.audit("doctor_message", channel=channel, sender_id=sender, detail=f"{_named(case)} by {by}", actor=by)
    return {"ok": True, "until": until}


def doctor_end(store, case, reach, by: str, note: str | None = None) -> dict:
    """`note`: what the chatbot tells the family as the doctor hands them back (its `doctor_ended`:
    the paediatric chatbot's "the questions come back" mid-check), if anything."""
    if reach is None:
        return {"error": "no such assessment"}
    _, channel, sender = reach
    if channel:
        store.finish_doctor(channel, sender)
        if note:
            store.queue_out(channel, sender, note)
            store.log_message(
                channel, sender, "out", kind="note", text=note, case_ref=_log_ref(case), programme=case.programme
            )
    store.audit(
        "doctor_ended", channel=channel or "", sender_id=sender or "", detail=f"{_named(case)} by {by}", actor=by
    )
    return {"ok": True}


def alert_list(store, admin: bool = True, staff_id: str | None = None, programmes: set[str] | None = None) -> dict:
    """Alerts; those meant for administrators only (for_role 'admin') when `admin`, and
    those addressed to one person (for_staff) only to `staff_id`; only those of `programmes`."""
    rows = store.alerts(60, admin=admin, staff_id=staff_id, programmes=programmes)
    for r in rows:
        r["family"] = who("phone", r.get("sender_id") or "")
        r["case"] = r.get("case_ref")
    return {"unseen": store.unseen_alerts(admin=admin, staff_id=staff_id, programmes=programmes), "alerts": rows}
