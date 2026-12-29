"""What staff do to any programme's case, and to the chatbots as a whole: stop one
chatbot or several for a family and send one of its agreed messages, resume them, talk to the family
as a doctor, pause one chatbot or all of them for every family, and the alerts list. Each acts on where the family is (`reach`:
household, channel, number) with the case's chatbot's own words (its description).
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import UTC
from typing import Any

from shalamar import languages, lines, programmes
from shalamar.paths import ROOT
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


def _named(case) -> str:
    """How a case is named in the Audit Log's own entries: one whose chatbot shows its own page
    (`Case.logged`) by its own id, as before; another by its case number."""
    return case.ref if case.logged else case.number


def chatbots_of(store, case, reach, of_staff: Collection[str]) -> list[dict]:
    """The chatbots staff may stop for this family from this case: the case's own first, then the
    others its numbers are registered for, of the programmes this staff member works in."""
    if reach is None:
        return []
    numbers = {n["phone"] for n in store.family_phones(reach[0])} | {reach[2] or ""}
    theirs = {p for number in numbers for p in store.programmes(number)}
    found = [
        d
        for d in programmes.described()
        if d.stopped_line and (d.programme == case.programme or (d.programme in theirs and d.programme in of_staff))
    ]
    return [
        {"programme": d.programme, "name": d.name, "stopped": bool(store.held(reach[0], d.programme))}
        for d in sorted(found, key=lambda d: d.programme != case.programme)
    ]


def stop(
    store, case, reach, described, message_id: str | None, by: str = "admin", others: Collection[str] = ()
) -> dict:
    """Stop this case's chatbot for the family, and `others` of theirs (programmes, `chatbots_of`),
    optionally sending one of the agreed staff messages. The family's later messages to them are
    kept, not answered."""
    if reach is None:
        return {"error": "Case not found."}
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
    stopped = [case.programme, *others]
    for programme in stopped:
        store.hold(household, programme, by=by, note=message_id or "")
    # The family is told at once, politely, that the chatbot is not available to them, never left
    # with silence: once, in the words of this case's chatbot, however many were stopped.
    notice = None
    if channel:
        new = [store.record_notice("family", store.held(household, p)["at"], channel, sender, p) for p in stopped]
        if new[0]:
            notice = described.stopped_line
            _tell(store, channel, sender, notice, case.programme, case.ref)
    if text:
        store.queue_out(channel, sender, text)
        store.log_message(
            channel,
            sender,
            "out",
            kind="staff",
            text=text,
            data={"by": by},
            case_ref=case.ref,
            programme=case.programme,
        )
        store.mark_seen(household, case.programme)
    store.audit(
        "staff_stopped",
        channel=channel or "",
        sender_id=sender or "",
        detail=f"{_named(case)}{_with(others)} by {by}" + (f" sent {message_id}" if text else " silently"),
        actor=by,
    )
    return {"ok": True, "sent": text, "notice": notice}


def _with(others: Collection[str]) -> str:
    """For the Audit Log: the other programmes the same stop or resume was for."""
    return f" and {', '.join(others)}" if others else ""


def _tell(store, channel: str, sender: str, text: str, programme: str, case_ref: str | None) -> None:
    """A chatbot notice (not available / available again), sent the way staff messages
    are and shown in the chat as the chatbot's."""
    store.queue_out(channel, sender, text)
    store.log_message(channel, sender, "out", kind="note", text=text, data={"notice": True}, case_ref=case_ref,
                      programme=programme)  # fmt: skip


def send(store, case, reach, described, message_id: str, by: str = "admin") -> dict:
    """One of the agreed staff messages, to a family already stopped."""
    if reach is None:
        return {"error": "Case not found."}
    household, channel, sender = reach
    text = next((m["text"] for m in described.staff_messages if m["id"] == message_id), None)
    if text is None:
        return {"error": "unknown message"}
    if not channel:
        return {"error": "no channel to reach this family on"}
    if not store.held(household, case.programme):
        store.hold(household, case.programme, by=by, note=message_id)
    store.queue_out(channel, sender, text)
    store.log_message(
        channel,
        sender,
        "out",
        kind="staff",
        text=text,
        data={"by": by},
        case_ref=case.ref,
        programme=case.programme,
    )
    store.mark_seen(household, case.programme)
    store.audit(
        "staff_message", channel=channel, sender_id=sender, detail=f"{_named(case)} {message_id} by {by}", actor=by
    )
    return {"ok": True, "sent": text}


def withdraw(store, case, reach, by: str, withdrawn: Callable[[list[str]], Any] | None = None) -> dict:
    """The family asked Shalamar to stop taking part in this programme's study: every number of
    theirs is withdrawn from it. The platform sends them nothing more for it (router.Outbox), their
    medicine reminders are cancelled, its chatbot is told (`withdrawn(numbers)`: its own check-ins are
    cancelled, and they are left out of its study export from now on), and the Audit Log records it. What they said
    before is kept; removing it is a separate request (numbers.remove_family). If they write
    again, the chatbot asks its consent again, as for anyone who has not agreed."""
    if reach is None:
        return {"error": "Case not found."}
    household, channel, sender = reach
    contact = store.household_contact(household)
    numbers = list(dict.fromkeys([p["phone"] for p in store.family_phones(household)]
                                 + ([contact[1]] if contact else []) + ([sender] if sender else [])))  # fmt: skip
    if not numbers:
        return {"error": "no number to withdraw for this family"}
    for number in numbers:
        store.set_consent(number, case.programme, "withdrawn")
    store.cancel_reminders(case.programme, numbers, "withdrawn from the study")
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


def resume(
    store, case, reach, described, by: str = "admin", case_of: CaseOf = None, others: Collection[str] = ()
) -> dict:
    """This case's chatbot answers the family again, and `others` of theirs. Every number that was
    told it was not available is told once that it is again, in this chatbot's words, the message kept
    under the case it is on now with it (`case_of`)."""
    if reach is None:
        return {"error": "Case not found."}
    household, channel, sender = reach
    told = []
    for programme in (case.programme, *others):
        if hold := store.held(household, programme):
            told += store.notices("family", hold["at"], programme)
            store.release(household, programme)
    for n in told:
        store.clear_notice(n)
    if described.resumed_line:
        for to, number in dict.fromkeys((n["channel"], n["sender_id"]) for n in told):
            now_on = (case_of(number, case.programme)[1] if case_of else None) or case.ref
            _tell(store, to, number, described.resumed_line, case.programme, now_on)
    store.audit(
        "staff_resumed",
        channel=channel or "",
        sender_id=sender or "",
        detail=f"{_named(case)}{_with(others)} by {by}",
        actor=by,
    )
    return {"ok": True}


# ----------------------------------------------------------------------
# One chatbot, or all of them, paused for every family at once (System status), e.g. for a
# problem found in its clinical rules, server maintenance, or the pilot paused. Families
# who write are told it is not available, and nothing else.
# ----------------------------------------------------------------------


MAX_PAUSE_NOTE = 300


def not_theirs_to_pause(user: dict, programme: str) -> dict | None:
    """What stops this staff member pausing or resuming this chatbot, or every chatbot (""). One there
    is no chatbot for is refused by what follows."""
    others = set(programmes.known()) - programmes.of_staff(user)
    if programme in others:
        return {"error": "You do not work in this chatbot."}
    if not programme and others:
        return {"error": "Only staff who work in every chatbot can pause or resume all of them."}
    return None


def pause_everyone(store, reason: str, by: str, note: str = "", programme: str = "", finishing: bool = False) -> dict:
    """Pause this programme's chatbot for every family, or every chatbot (""). `finishing` (before an
    update, tools/update.py): families in the middle of a check may finish it."""
    reasons = {r["id"]: r for r in _AVAILABILITY["pause_reasons"]}
    note = " ".join((note or "").split())
    if programme and programme not in programmes.known():
        return {"error": "Choose a chatbot."}
    if reason not in reasons:
        return {"error": "Choose a reason."}
    if reasons[reason].get("needs_note") and not note:
        return {"error": "Enter the reason for pausing."}
    if len(note) > MAX_PAUSE_NOTE:
        return {"error": f"Use at most {MAX_PAUSE_NOTE} characters for the note."}
    if store.paused(programme):
        return {"error": "The chatbot is already paused for everyone."}
    store.pause(programme, by=by, reason=reason, note=note, finishing=finishing)
    why = reasons[reason]["label"] + (f" ({note})" if note else "")
    if programme:
        store.audit("paused_one", detail=f"{programme}: {why} by {by}", actor=by)
    else:
        store.audit("paused_all", detail=f"{why} by {by}", actor=by)
    return {"ok": True, "paused": pause_state(store)}


def resume_everyone(store, by: str, case_of: CaseOf = None, programme: str = "") -> dict:
    """End the pause of this programme's chatbot, or of every chatbot (""). Each family told while it
    was paused, or that an update was about to stop it (tools/update.py), is told once that it is
    available again, the message kept under the case it is on now with the chatbot it is talking to
    (`case_of`); one whose chatbot has a pause of its own is told when that ends."""
    was = store.end_pause(programme)
    if was is None:
        return {"error": "The chatbot is not paused."}
    told = set()
    for n in [*store.notices("all", was["at"], programme), *store.notices("update", was["at"], programme)]:
        store.clear_notice(n)
        if still := store.paused(n["programme"]):
            store.record_notice("all", still["at"], n["channel"], n["sender_id"], n["programme"])
        elif (n["channel"], n["sender_id"]) not in told:
            told.add((n["channel"], n["sender_id"]))
            _tell(
                store,
                n["channel"],
                n["sender_id"],
                _AVAILABILITY["resumed_all"],
                *(case_of(n["sender_id"], programme or None) if case_of else (programme, None)),
            )
    detail = f"by {by}, {len(told)} famil{'y' if len(told) == 1 else 'ies'} told"
    if programme:
        store.audit("resumed_one", detail=f"{programme}: {detail}", actor=by)
    else:
        store.audit("resumed_all", detail=detail, actor=by)
    return {"ok": True, "told": len(told)}


def pause_state(store) -> dict:
    """For System status: whether every chatbot is paused, or any on its own, since when, by whom and
    why."""
    reasons = [{"needs_note": False, **r} for r in _AVAILABILITY["pause_reasons"]]

    def shown(programme: str) -> dict | None:
        p = store.paused(programme)
        if p is None or p["programme"] != programme:
            return None
        label = next((r["label"] for r in reasons if r["id"] == p["reason"]), p["reason"])
        wrote = len({n["sender_id"] for n in store.notices("all", p["at"], programme)})
        return {**p, "reason_label": label, "wrote": wrote}

    chatbots = [
        {"programme": d.programme, "name": d.name, "paused": shown(d.programme)} for d in programmes.described()
    ]
    return {"paused": shown(""), "chatbots": chatbots, "reasons": reasons}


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
        return {"error": "Enter a message."}
    if len(text) > MAX_DOCTOR_TEXT:
        return {"error": f"Use at most {MAX_DOCTOR_TEXT} characters for the message."}
    if reach is None:
        return {"error": "Case not found."}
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
    language = getattr(store, "family_language", lambda *_: None)(sender)
    hospital = lines.catalogue(ROOT / "languages").get("emergency.place.name")
    shown = f"{lines.agreed(hospital, language) or lines.agreed(hospital, languages.BASE)}: {text}"
    store.queue_out(channel, sender, shown)
    store.log_message(
        channel,
        sender,
        "out",
        kind="doctor",
        text=shown,
        data={"by": by},
        case_ref=case.ref,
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
        return {"error": "Case not found."}
    _, channel, sender = reach
    if channel:
        store.finish_doctor(channel, sender)
        if note:
            store.queue_out(channel, sender, note)
            store.log_message(
                channel, sender, "out", kind="note", text=note, case_ref=case.ref, programme=case.programme
            )
    store.audit(
        "doctor_ended", channel=channel or "", sender_id=sender or "", detail=f"{_named(case)} by {by}", actor=by
    )
    return {"ok": True}


def alert_list(
    store,
    clinical: bool = True,
    admin: bool = True,
    registry: bool = True,
    staff_id: str | None = None,
    programmes: set[str] | None = None,
) -> dict:
    """Alerts: the clinical ones of `programmes` when `clinical` (those addressed to one person,
    for_staff, only to `staff_id`), the system's when `admin`, and when `registry` those about a number no
    chatbot is known for, with the number in full: it is on no case and in no registry."""
    mine = {"clinical": clinical, "admin": admin, "registry": registry, "staff_id": staff_id, "programmes": programmes}
    rows = store.alerts(60, **mine)
    for r in rows:
        r["family"] = who("phone", r.get("sender_id") or "")
        r["phone"] = (r.get("sender_id") or "") if r["for_role"] == "registry" else ""
        r["case"] = r.get("case_ref")
    return {"unseen": store.unseen_alerts(**mine), "alerts": rows}
