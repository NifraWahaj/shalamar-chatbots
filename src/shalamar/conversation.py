"""
The conversation, independent of how the parent is reaching us.

    conv = Conversation(Engine(), SQLiteStore())
    replies = conv.handle("whatsapp", "+923001234567", "my baby is coughing")

Nothing in this file knows about HTTP, webhooks or terminals. A channel is
a name and a sender id; a message is text; the answer is a list of Reply.
The web server is one adapter over this, and WhatsApp will be another -
which is the point. Adding a channel should not touch anything here.

Two consequences of that, both deliberate:

  - No session objects. State lives in the store, keyed by channel and
    sender. WhatsApp gives no session, and a reply may arrive the next
    morning, so anything held in memory would be gone by then.

  - The bot never assumes it is mid-sentence. Every message is handled
    from stored state, so a restart, a duplicate webhook or a six-hour
    gap all behave the same way.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from shalamar import access as acc
from shalamar import auth, child_codes, clock, medicine, programmes, urdu, voice
from shalamar import checkins as chk
from shalamar import speaker as spk
from shalamar.ages import MONTHS_PER_UNIT, describe, parse_age

# Re-exported: the adapters, the tools and the tests have always imported these
# from here, and conversation.py stays the one import for everything conversational.
from shalamar.answers import (
    _FINISH_WORDS,
    _HEALTH_WORDS,
    _NEITHER,
    _NOT_MEASURED,
    _PICTURE_WORDS,
    _SWITCH_WORDS,
    AMBIGUOUS_AGE,
    OUT_OF_RANGE,  # noqa: F401
    RESUME_OPTIONS,
    _asked_source,
    _bare_unit,
    _cannot_attend,
    _is_acknowledgement,
    _is_greeting,
    _mentioned,
    _out_of_scope_quote,
    _OutOfRange,
    _plausible_name,
    _resume_choice,
    _tidy,
    _wants_back,
    _wants_language,
    _wants_restart,
    _wants_voice,
    _yes_no,
    names_a_checked_symptom,
    opened_by_words,
    parse_answer,
    said_symptoms,
)
from shalamar.engine import Engine
from shalamar.questions import (
    collect_signs,
    needed_questions,
    question_text,
    state_token,  # noqa: F401
)
from shalamar.replies import (
    _LANGUAGE,
    _READ_ALOUD,
    BOOL_OPTIONS,
    Reply,
    _aloud,
    _bool_options,
    _picture,
)
from shalamar.results import (  # noqa: F401
    _day,
    _emergency_result,
    _join,
    _tier_word,
    _vaccines_due,
    format_result,
    home_care,
    not_covered,
    personal_result,
    return_advice,
)
from shalamar.store import Child, SQLiteStore

# What a returning parent picks from, and what registering a new child needs.
CHOICE_OTHER = "__other__"

# Upper bound of the guideline. Below 2 months the rules route the child out
# themselves; above 5 years there is nothing to assess against, so the
# conversation says so rather than pretending to triage.
MAX_AGE_MONTHS = 60

# "in 30 seconds", "half a minute", "15 sec", "آدھا منٹ": a count over part of a minute.
_PART_OF_MINUTE = re.compile(
    r"\b(sec|secs|second|seconds|half|aadha|adha|aadhe|adhe)\b|\d\s*s\b|سیکنڈ|آدھ|آدھا|آدھے", re.IGNORECASE
)
# "in 60 seconds": a full minute after all, taken as it is.
_FULL_MINUTE = re.compile(r"\b60\s*(s|sec|secs|second|seconds)\b|٦٠|۶۰", re.IGNORECASE)


def _fifth_birthday_passed(dob: str | None) -> bool:
    """Whether a child with this date of birth has had their 5th birthday, by the calendar (an
    age in months computed from days can fall just short of 60 on the birthday itself)."""
    if not dob:
        return False
    try:
        born = date.fromisoformat(dob[:10])
    except ValueError:
        return False
    today = datetime.now(UTC).date()
    try:
        fifth = born.replace(year=born.year + 5)
    except ValueError:  # born on 29 February
        fifth = born.replace(year=born.year + 5, month=3, day=1)
    return today >= fifth


def _checkin_id(pending: str | None) -> str:
    """The check-in a `pending` of "checkin:<id>:<question number>" belongs to. The number gives
    each question its own state token (questions.state_token), so an old tap is not an answer."""
    parts = (pending or "").split(":")
    return parts[1] if len(parts) > 1 else ""


# The consent in Urdu, typed or tapped (its button is "I agree / متفق ہوں" before the language is asked).
_AGREE_UR = "متفق ہوں"
# A photo, voice note or document in the middle of a check (Conversation.unreadable).
# Kept in place of what an unregistered number wrote: only that it wrote, and when.
NOT_KEPT = "(message not kept: this number is not registered)"
UNREADABLE_MID_CHECK = (
    "I can only read written messages, not photos, voice notes or documents. Please answer this question:"
)

_AGREE_WORDS = (
    "متفق ہوں",
    "میں متفق ہوں",
    "i agree / متفق ہوں",
    "haan",
    "han",
    "ji",
    "ji haan",
    "theek hai",
    "theek",
    "thik hai",
    "ٹھیک ہے",
    "ہاں",
    "جی",
    "جی ہاں",
)
_DECLINE_WORDS = ("نہیں", "nahi", "nahin", "متفق نہیں", "میں متفق نہیں ہوں", "i don't agree / نہیں")


class Conversation:
    def __init__(self, engine: Engine, store: SQLiteStore, require_enrolment: bool = True):
        self.engine = engine
        self.store = store
        # Off only for testing. The pilot runs
        # with it on.
        self.require_enrolment = require_enrolment

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def handle(self, channel: str, sender_id: str, text: str) -> list[Reply]:
        """Answer one message in the family's language (the questions and buttons in Urdu for
        a family who chose it, src/shalamar/urdu.py)."""
        token = _LANGUAGE.set(self._language_of(sender_id))
        aloud = _READ_ALOUD.set(self._reads_aloud(sender_id))
        try:
            return urdu.for_family(self.store, sender_id, self._handle_message(channel, sender_id, text))
        finally:
            _LANGUAGE.reset(token)
            _READ_ALOUD.reset(aloud)

    # ------------------------------------------------------------------
    # For the platform's menu (src/shalamar/router.py), when there is more than one chatbot
    # ------------------------------------------------------------------
    def carry_on(self, channel: str, sender_id: str) -> list[Reply]:
        """Picked from the menu: the question that was waiting is asked again, or a check starts."""
        token = _LANGUAGE.set(self._language_of(sender_id))
        aloud = _READ_ALOUD.set(self._reads_aloud(sender_id))
        try:
            state = self.store.get_conversation(channel, sender_id)
            # The question on screen, with its instruction (or a new check); for the steps before
            # the questions, the last thing asked.
            replies = self._carry_on(channel, sender_id, state)
            again = self.store.last_question(channel, sender_id) if not replies else None
            if again:
                replies = [Reply(again["kind"], again["text"], again["data"])]
            self._log(channel, sender_id, "(chose a child's illness from the menu)", replies,
                      pending=state.get("pending") if state else None)  # fmt: skip
            return urdu.for_family(self.store, sender_id, replies)
        finally:
            _LANGUAGE.reset(token)
            _READ_ALOUD.reset(aloud)

    def awaits_reply(self, channel: str, sender_id: str) -> bool:
        """Whether this chatbot is waiting on this family whatever the menu says: a check-in or a
        medicine reminder it sent, or staff have stopped it for them (or paused it for everyone),
        which it answers itself."""
        if self.paused_all() or self.stopped(channel, sender_id):
            return True
        state = self.store.get_conversation(channel, sender_id)
        if state and state["stage"] in ("checkin", "checkin_wait"):
            return True
        if hasattr(self.store, "open_medicine_prompts"):
            since = (datetime.now(UTC) - timedelta(hours=medicine.OPEN_HOURS)).isoformat(timespec="seconds")
            return bool(self.store.open_medicine_prompts(channel, sender_id, since))
        return False

    def follows_outcome(self, channel: str, sender_id: str, text: str) -> bool:
        """Whether a message after this chatbot's outcome still belongs to it: "thanks", or "I
        can't get there" after an emergency. Anything else after an outcome goes to the menu."""
        state = self.store.get_conversation(channel, sender_id)
        if not state or state["stage"] != "done":
            return False
        if _is_acknowledgement(text):
            return True
        aid = state.get("assessment_id")
        outcome = self.store.outcome_before(aid) if aid and hasattr(self.store, "outcome_before") else None
        return outcome == "pink" and _cannot_attend(text)

    def _language_of(self, sender_id: str) -> str | None:
        chosen = getattr(self.store, "family_language", None)
        return chosen(sender_id) if chosen else None

    def _reads_aloud(self, sender_id: str) -> bool:
        """Whether this family gets the questions as voice notes: on unless they wrote "voice
        off" (no choice recorded means on), and only in a language we have recordings for."""
        asked = getattr(self.store, "family_read_aloud", None)
        if asked is None:
            return False
        return asked(sender_id) is not False and voice.spoken(self._language_of(sender_id))

    def _handle_message(self, channel: str, sender_id: str, text: str) -> list[Reply]:
        """Answer one message, and keep both sides of the exchange.

        What the family actually wrote, next to what was read from it and
        what they were told, is what lets a clinician check an outcome; the
        answers alone lose how the parent put things."""
        before = self.store.get_conversation(channel, sender_id)
        paused = self.paused_all()
        if paused:
            # Paused for every family (System status). Kept, not answered; an emergency is
            # still answered, and each number is told once that the chatbot is not available.
            replies = self._emergency_typed(channel, sender_id, (text or "").strip(), close=False) or []
            if not replies:
                # Told every time they write, never left without a reply (silence
                # looked like a broken chatbot). Recorded so they are told when it is back on.
                self.store.record_notice("all", paused["at"], channel, sender_id)
                replies = [Reply("note", self.engine.rules["availability"]["paused_all"])]
                self._alert(
                    "paused_writing",
                    "A family wrote while the chatbot was paused",
                    channel,
                    sender_id,
                    before,
                    level="warn",
                    key=f"paused_writing:{sender_id}:{paused['at']}",
                )
            self._log(channel, sender_id, text, replies, pending=before.get("pending") if before else None)
            return replies
        if hold := self.stopped(channel, sender_id):
            # Staff have stopped the assistant for this family. What they
            # send is still kept, so staff can see it, and only gets the
            # "not available" notice - except an emergency, which is always
            # answered: silencing the assistant must not remove its safety net.
            replies = self._emergency_typed(channel, sender_id, (text or "").strip(), close=False) or []
            if not replies:
                # Told every time they write, never left without a reply (silence
                # looked like a broken chatbot). Recorded so they are told when it resumes.
                self.store.record_notice("family", hold["at"], channel, sender_id)
                replies = [Reply("note", self.engine.rules["availability"]["stopped"])]
                self._alert(
                    "stopped_writing",
                    "A stopped family is still writing",
                    channel,
                    sender_id,
                    before,
                    level="warn",
                    key=f"stopped_writing:{sender_id}:{hold.get('at', '')}",
                )
            self._log(channel, sender_id, text, replies, pending=before.get("pending") if before else None)
            return replies
        # An answer to a medicine reminder (src/shalamar/medicine.py) is kept on the medicine's case and
        # answered there, whatever the family is in the middle of; it is not part of a check.
        med = medicine.answer(self, channel, sender_id, text)
        if med is not None:
            return med
        replies = self._handle(channel, sender_id, text)
        self._log(channel, sender_id, text, replies, pending=before.get("pending") if before else None)
        return replies

    def unreadable(self, channel: str, sender_id: str, what: str, reply: str, urgent: str = "") -> list[Reply]:
        """A voice note, photo or anything else the chatbot cannot open. It is kept in the
        conversation as "(sent a voice note)", so staff can see it arrived. While the chatbot is
        stopped for the family or paused for everyone, it is treated like any message then: kept,
        not answered. Otherwise the family gets `reply` (please type), and `urgent` (the
        emergency / 1122 line) under it the first time only in a check: a parent who sends three
        voice notes is told once, not three times."""
        note = f"({what})"
        if self.paused_all() or self.stopped(channel, sender_id) or self._unregistered(sender_id):
            # An unregistered number gets the same "please register" reply as for a written
            # message, without the 1122 line (Nifra, 22 Dec 2026).
            return self.handle(channel, sender_id, note)
        before = self.store.get_conversation(channel, sender_id)
        if urgent:
            told = before is not None and "unreadable_urgent" in before["intros"]
            if not told:
                reply = f"{reply}\n\n{urgent}"
                if before is not None:  # no check yet: say it every time, and start nothing
                    self.store.save_conversation(channel, sender_id, intros=before["intros"] | {"unreadable_urgent"})
        replies = [Reply("note", reply)]
        again = self.store.last_question(channel, sender_id) if before is not None else None
        if before is not None and before.get("stage") not in (None, "done") and again:
            # In the middle of a check: the question that was waiting is sent again under the
            # note, so the parent need not scroll up for it (found on a phone test).
            # The 1122 line (the first time) above, so "please answer this question" sits just
            # over the question.
            first = reply.split("\n\n", 1)
            replies = [
                Reply("note", "\n\n".join([*first[1:], UNREADABLE_MID_CHECK])),
                Reply(again["kind"], again["text"], again["data"]),
            ]
        self._log(channel, sender_id, note, replies, pending=before.get("pending") if before else None)
        return replies

    def stale_tap(self, channel: str, sender_id: str) -> list[Reply]:
        """A button tapped on a question this family answered long ago (see `state_token`).

        Treated like a message the chatbot cannot read: kept on the record so staff can see the
        parent did answer something, and answered with a line telling them which question is
        live. The question itself is not sent again - it is the message directly above, and
        repeating it would push it further up the screen.
        """
        block = self.engine.rules.get("buttons", {})
        before = self.store.get_conversation(channel, sender_id)
        # The check has finished (or there is none): there is no "last question" to answer.
        waiting = before is not None and before.get("stage") != "done"
        note = block.get("stale" if waiting else "stale_done") or block.get("stale", "")
        if not note:
            return []
        replies = [Reply("note", note)]
        self._log(
            channel,
            sender_id,
            "(tapped an answer to an earlier question)",
            replies,
            pending=before.get("pending") if before else None,
        )
        return replies

    def _who(self, sender_id: str, child_id: str | None) -> str:
        """ "Ayesha (Mother, ...4567)", for an alert."""
        child = self.store.get_child(child_id) if child_id else None
        relation = getattr(self.store, "relation_of", lambda p: "")(sender_id)
        digits = "".join(c for c in sender_id if c.isdigit())
        number = f"...{digits[-4:]}" if len(digits) >= 9 else ""
        tag = ", ".join(x for x in (relation, number) if x)
        return (child.label if child else "A family") + (f" ({tag})" if tag else "")

    def _alert(
        self,
        kind,
        title,
        channel,
        sender_id,
        state,
        *,
        level="warn",
        detail="",
        key=None,
        assessment_id=None,
        child_id=None,
        for_role="",
    ) -> None:
        """Raise an alert for staff, if the store keeps them."""
        add = getattr(self.store, "add_alert", None)
        if add is None:
            return
        state = state or {}
        child_id = child_id or state.get("child_id")
        add(
            kind,
            title,
            level=level,
            detail=detail or self._who(sender_id, child_id),
            assessment_id=assessment_id or state.get("assessment_id"),
            child_id=child_id,
            sender_id=sender_id,
            key=key,
            **({"for_role": for_role} if for_role else {}),
        )

    def paused_all(self) -> dict | None:
        """Whether the chatbot is paused for every family (System status)."""
        paused = getattr(self.store, "paused_all", None)
        return paused() if paused else None

    def _child(self, child_id: str) -> Child:
        """A child the conversation is already about: on record by this point."""
        child = self.store.get_child(child_id)
        if child is None:
            raise LookupError(f"child {child_id} is not on record")
        return child

    def _conversation(self, channel: str, sender_id: str) -> dict:
        """The conversation with this number: started by this point."""
        state = self.store.get_conversation(channel, sender_id)
        if state is None:
            raise LookupError(f"no conversation with {channel}:{sender_id[-4:]}")
        return state

    def stopped(self, channel: str, sender_id: str) -> dict | None:
        """Whether staff have stopped the assistant for this family."""
        held = getattr(self.store, "held", None)
        if held is None:
            return None
        return held(self.store.household_for(channel, sender_id))

    def _unregistered(self, sender_id: str) -> bool:
        """A number nobody has registered: what it writes is not kept (only that it wrote, and
        when), since it has not agreed to anything."""
        return self.require_enrolment and acc.state_of(self.store.enrolment(sender_id)) == acc.UNKNOWN

    def _log(self, channel, sender_id, text, replies, pending=None) -> None:
        urdu.for_family(self.store, sender_id, replies)  # recorded as the family saw it
        log = getattr(self.store, "log_message", None)
        if log is None:
            return
        if text is not None and self._unregistered(sender_id):
            text = NOT_KEPT
        state = self.store.get_conversation(channel, sender_id)
        aid = state.get("assessment_id") if state else None
        if text is not None:
            data = {"pending": pending} if pending else {}
            to_doctor = next((r for r in replies if r.kind == "to_doctor"), None)
            if to_doctor:
                data["to_doctor"] = to_doctor.data.get("by", "")
            log(channel, sender_id, "in", kind="text", text=(text or "").strip(), data=data or None, assessment_id=aid)
        for r in replies:
            if r.kind in ("understood", "to_doctor"):
                continue
            log(channel, sender_id, "out", kind=r.kind, text=r.text, data=r.data, assessment_id=aid)
        if aid:
            self.store.attach_messages(channel, sender_id, aid)

    def _emergency_typed(self, channel: str, sender_id: str, text: str, *, close: bool = True) -> list[Reply] | None:
        """An emergency typed in the chat ("not breathing"): the emergency reply, and staff are
        alerted - on every route, paused and stopped included. None if it is not one."""
        if self._unregistered(sender_id):
            # A number nobody registered gets only the "please register" reply, even for an
            # emergency, and raises no staff alert (Nifra, 22 Dec 2026).
            return None
        emergency = self._emergency(text, channel, sender_id)
        if not emergency:
            return None
        self.store.audit("emergency_bypass", channel=channel, sender_id=sender_id, detail=text[:120])
        # Staff are alerted as for any emergency ("not breathing" once got the emergency reply
        # and no alert). One alert per check under way, or per hour otherwise, so a parent
        # typing it three times raises it once.
        now_state = self.store.get_conversation(channel, sender_id) or {}
        aid = now_state.get("assessment_id")
        active = bool(aid) and getattr(self.store, "assessment_active", lambda _a: True)(aid)
        self._alert(
            "emergency",
            "Emergency: the family wrote an emergency in the chat",
            channel,
            sender_id,
            now_state if active else {k: v for k, v in now_state.items() if k != "assessment_id"},
            level="bad",
            key=f"emergency:{aid}" if active else f"emergency_words:{sender_id}:{datetime.now(UTC):%Y%m%d%H}",
        )
        # Only a check still under way is closed as an emergency: a finished one keeps its own
        # findings (a new emergency is a new episode, raised by the alert above).
        # Paused or stopped (`close=False`): answered and alerted, and the conversation is kept
        # as it was for when the chatbot is back on.
        if not close:
            return emergency
        if active:
            self._close_as_emergency(channel, sender_id)
        self.store.clear_conversation(channel, sender_id)
        return emergency

    def _handle(self, channel: str, sender_id: str, text: str) -> list[Reply]:
        text = (text or "").strip()

        # Checked before anything else, at any point in the conversation, for a
        # registered number. A caregiver saying the child is not breathing has told
        # us there is no time for an assessment, and asking their name next would be
        # indefensible. A number nobody registered skips this and gets only the
        # "please register" reply below.
        emergency = self._emergency_typed(channel, sender_id, text)
        if emergency:
            return emergency

        # Access is checked after the emergency bypass and before anything
        # else. A registered caregiver whose child is not breathing is never
        # told to send a code first.
        gate = self._access(channel, sender_id, text)
        if gate is not None:
            return gate

        state = self.store.get_conversation(channel, sender_id)

        # A doctor is talking to this family: everything they write goes to the doctor, and the
        # chatbot stays quiet (an emergency was answered above). Even a "yes" that would answer the
        # chatbot's pending question is the doctor's: in testing, a "yes" to the doctor was
        # taken as a danger-sign answer and changed the result.
        doctor = getattr(self.store, "doctor_active", lambda *a: None)(channel, sender_id)
        if doctor and text:
            self._alert(
                "doctor_reply",
                f"The family replied to {doctor['by']}",
                channel,
                sender_id,
                state,
                level="info",
                key=f"doctor_reply:{sender_id}:{doctor['until']}",
            )
            replies = [Reply("to_doctor", data={"by": doctor["by"]})]
            # The first message after each of the doctor's is confirmed, so the family knows it
            # arrived; the rest of a back-and-forth is not, as in any chat with a person.
            last_out = getattr(self.store, "last_out_kind", lambda *a: None)(channel, sender_id)
            if last_out == "doctor":
                replies.insert(0, Reply("note", self.engine.rules["doctor_chat"]["sent"].format(by=doctor["by"])))
            return replies
        if not doctor and getattr(self.store, "doctor_chat", lambda *a: None)(channel, sender_id):
            # The doctor's chat has ended (or timed out). This message may still be meant for
            # the doctor, so it is not taken as an answer: the chatbot asks its question again.
            self.store.end_doctor(channel, sender_id)
            again = self.store.last_question(channel, sender_id)
            # Only when nothing has been asked since: a check-in or a new question sent after the
            # doctor finished is what this message answers (found on a phone test: a check-in's
            # first answer was taken as a message for the doctor).
            asked_since = getattr(self.store, "last_out_kind", lambda *a: None)(channel, sender_id) in (
                "question",
                "choice",
            )
            if state is not None and state.get("stage") not in (None, "done") and again and not asked_since:
                return [
                    Reply("note", self.engine.rules["doctor_chat"]["back"]),
                    Reply(again["kind"], again["text"], again["data"]),
                ]

        # An assessment left part-finished goes stale. Resuming it days later
        # would fold answers about last week's illness into this week's, and
        # `updated_at` was being written on every save but never read, so that
        # is exactly what happened. The interval lives in the rulebook.
        if state is not None and state["stage"] == "resuming":
            return self._resume(channel, sender_id, state, text)
        if state is not None and state["stage"] == "switch":
            return self._switch(channel, sender_id, state, text)

        # A parent who comes back to a half-finished assessment after a long
        # gap is asked which they want, rather than being told. They know
        # whether it is the same illness and we do not.
        # Nothing is thrown away either way: the answers stay on the record.
        if state is not None and self._long_gap(state) and not _wants_restart(text) and not _wants_back(text):
            self.store.audit("resume_offered", channel=channel, sender_id=sender_id, detail=state.get("updated_at", ""))
            self.store.save_conversation(channel, sender_id, stage="resuming", paused_stage=state["stage"])
            return [
                Reply(
                    "choice",
                    "You have an assessment already under way. Carry on with it, or start again?",
                    {"options": list(RESUME_OPTIONS)},
                )
            ]

        # The voice notes on or off, at any point and whether or not a check is under way: the
        # parent asked for them and must be able to stop them without starting anything.
        if (wanted := _wants_voice(text)) is not None and hasattr(self.store, "set_family_read_aloud"):
            return self._switch_voice(channel, sender_id, wanted)

        # The language, the same way, at any point. Not while the language question is the
        # thing on screen: that is the question answering itself, and it has more to do
        # afterwards (the voice notes).
        if (
            (other := _wants_language(text)) is not None
            and hasattr(self.store, "set_family_language")
            and other != self._language_of(sender_id)
            and not (state is not None and state["stage"] == "language")
        ):
            return [*self._switch_language(channel, sender_id, other), *self._carry_on(channel, sender_id, state)]

        # A way out, at any point. Without one a parent who cannot answer the
        # question in front of them has no move left except to stop using the
        # assistant, and we never learn that they did. Deliberately narrow:
        # only an explicit request counts, because "hi" halfway through is
        # usually someone checking the line is alive, not asking to start over.
        if state is not None and _wants_restart(text):
            self.store.audit("restarted", channel=channel, sender_id=sender_id, detail=state.get("stage", ""))
            if state.get("assessment_id"):
                self.store.abandon_assessment(state["assessment_id"])
            self.store.clear_conversation(channel, sender_id)
            return [
                Reply("note", "Starting again. Nothing you told me is lost - it stays on the record for the clinic."),
                *self._begin(channel, sender_id),
            ]

        # A tapped wrong answer is common on a phone. Without a way back the
        # only options were living with it or starting the whole thing again.
        if state is not None and _wants_back(text):
            return self._go_back(channel, sender_id, state)

        if state is None:
            return self._begin(channel, sender_id)

        stage = state["stage"]
        if stage == "confirm_subject":
            return self._confirm_subject(channel, sender_id, state, text)
        if stage == "describe":
            return self._describe_first(channel, sender_id, state, text)
        if stage == "identify":
            return self._identify(channel, sender_id, state, text)
        if stage == "naming":
            return self._name_child(channel, sender_id, state, text)
        if stage == "aging":
            return self._age_child(channel, sender_id, state, text)
        if stage == "opening":
            return self._opening(channel, sender_id, state, text)
        if stage == "harm_check":
            return self._harm_answer(channel, sender_id, state, text)
        if stage == "asking":
            return self._asking(channel, sender_id, state, text)
        if stage == "language":
            return self._language_answer(channel, sender_id, state, text)
        if stage == "read_aloud":
            # The voice-note question is no longer asked (voice notes are on by default); a
            # conversation left waiting on it goes straight on.
            return self._after_language(channel, sender_id, state.get("child_id"))
        if stage == "immunisation":
            return self._immunisation_answer(channel, sender_id, state, text)
        if stage == "checkin":
            return self._checkin_answer(channel, sender_id, state, text)
        if stage == "checkin_wait":
            return self._checkin_questions(channel, sender_id, state)
        return self._finished(channel, sender_id, state, text)

    def _go_back(self, channel, sender_id, state) -> list[Reply]:
        """Undo the family's last answer and ask that question again.

        Works mid-assessment and after the outcome. The answer is removed
        from the assessment, but the exchange stays in the conversation
        record and the change is audited, so a clinician can see it."""
        aid = state.get("assessment_id")
        if state.get("stage") in ("checkin", "checkin_wait"):
            # A check-in's answers are not the check's: going back here would take an answer off
            # the original check. Not offered in a check-in.
            return [Reply("note", "There is no earlier answer to go back to.")]
        last = self.store.last_answer(aid) if aid else None
        if last is None or last["name"] not in self.engine.signs:
            return [Reply("note", "There is no earlier answer to go back to.")]
        if state.get("stage") in ("done", "immunisation"):
            self.store.reopen_assessment(aid)
        self.store.remove_fact(aid, last["name"])
        self.store.save_conversation(
            channel,
            sender_id,
            stage="asking",
            pending=last["name"],
            retried=state.get("retried", set()) - {last["name"]},
        )
        self.store.audit(
            "answer_undone",
            channel=channel,
            sender_id=sender_id,
            child_id=state.get("child_id") or "",
            detail=f"{aid} {last['name']}={json.dumps(last['value'])}",
        )
        return [Reply("note", "No problem, let's redo that one."), *self._ask(last["name"], None)]

    def _finished(self, channel, sender_id, state, text) -> list[Reply]:
        """A message once the assessment is over."""
        # Sent to emergency and saying they cannot get there: one line (call 1122) and staff
        # alerted to phone them. Never a fresh assessment, and no care advice.
        aid = state.get("assessment_id")
        outcome = self.store.outcome_before(aid) if aid and hasattr(self.store, "outcome_before") else None
        if outcome == "pink" and _cannot_attend(text):
            return self._cannot_attend(channel, sender_id, state, aid)
        # A message after a finished assessment starts a fresh one - unless
        # it is just an acknowledgement. "ok" is how a person closes a
        # conversation, not how they ask for another assessment.
        if _is_acknowledgement(text):
            child = self.store.get_child(state["child_id"]) if state.get("child_id") else None
            name = child.label if child else "your child"
            return [Reply("note", self.engine.rules["conversation"]["closing"].format(name=name))]
        return self._begin(channel, sender_id)

    def _cannot_attend(self, channel, sender_id, state, aid) -> list[Reply]:
        """An emergency family that says it cannot get there: told to call 1122, staff alerted."""
        self._alert(
            "cannot_attend",
            "Sent to emergency, family can't get there: phone them",
            channel,
            sender_id,
            state,
            level="bad",
            key=f"cannot_attend:{aid}",
        )
        self.store.audit(
            "cannot_attend",
            channel=channel,
            sender_id=sender_id,
            child_id=state.get("child_id"),
            detail=f"{aid} pink",
        )
        return [Reply("note", self.engine.rules["cannot_attend"]["pink"])]

    def _long_gap(self, state: dict) -> bool:
        """Long enough since the last message to be worth asking about.

        This decides whether to ASK, not what to do - asking after a gap
        that turns out to be the same illness costs a parent one tap, while
        deciding wrongly either loses their answers or mixes two illnesses
        together. Only part-finished assessments qualify: one that already
        produced an outcome is not resumed anyway.
        """
        hours = self.engine.rules.get("conversation", {}).get("ask_after_hours")
        if not hours or state.get("stage") in (
            None,
            "done",
            "resuming",
            "switch",
            "immunisation",
            "checkin",
            "checkin_wait",
        ):
            return False
        stamp = state.get("updated_at")
        if not stamp:
            return False
        try:
            last = datetime.fromisoformat(stamp)
        except ValueError:
            return False
        return (datetime.now(last.tzinfo) - last) > timedelta(hours=hours)

    def _resume(self, channel, sender_id, state, text) -> list[Reply]:
        """Their answer to "carry on, or start again?"."""
        choice = _resume_choice(text)

        if choice == "fresh":
            self.store.audit("resume_declined", channel=channel, sender_id=sender_id)
            # The unfinished one is closed, not left "in progress" on the staff pages for good.
            if state.get("assessment_id"):
                self.store.abandon_assessment(state["assessment_id"])
            self.store.clear_conversation(channel, sender_id)
            return self._begin(channel, sender_id)

        if choice == "continue":
            self.store.audit("resumed", channel=channel, sender_id=sender_id)
            back = state.get("paused_stage") or "asking"
            self.store.save_conversation(channel, sender_id, stage=back, paused_stage=None)
            pending = state.get("pending")
            if back == "asking" and pending:
                return [Reply("note", "Carrying on."), *self._ask(pending, None)]
            return [Reply("note", "Carrying on."), *self._next(channel, sender_id)]

        return [
            Reply(
                "choice",
                "Carry on with the assessment already under way, or start again?",
                {"options": list(RESUME_OPTIONS)},
            )
        ]

    def _emergency(self, text: str, channel: str = "", sender_id: str = "") -> list[Reply] | None:
        """An immediate emergency stated in the message, if there is one."""
        block = self.engine.rules.get("emergency", {})
        phrases = block.get("phrases", [])
        if not phrases or not text:
            return None
        t = " ".join(text.lower().replace("-", " ").replace("’", "'").split())
        whole = t.strip(" !.?۔؟")
        # Whole words, so a short Roman Urdu phrase is not found inside a longer word.
        found = next((p for p in phrases if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", t)), None)
        if found is None and whole not in block.get("whole_message", []):
            return None
        said = found or whole
        return [
            _emergency_result(
                self.engine,
                self._name_now(channel, sender_id),
                [self.engine.rules["result"]["you_told_us"].format(quote=said)],
                list(block.get("extra", [])),
            )
        ]

    def _close_as_emergency(self, channel: str, sender_id: str) -> None:
        """An emergency told at once ends the check under way as an emergency, so the case shows
        its outcome on the staff pages rather than "in progress" for good."""
        state = self.store.get_conversation(channel, sender_id) if sender_id else None
        aid = state.get("assessment_id") if state else None
        if not aid:
            return
        result = SimpleNamespace(
            colour="pink", action=self.engine.tiers["pink"]["action"], escalated=False, findings=[]
        )
        self.store.complete_assessment(aid, result, self.engine.version)

    def _name_now(self, channel: str, sender_id: str) -> str | None:
        """The child this conversation is about, if one has been picked yet."""
        state = self.store.get_conversation(channel, sender_id) if sender_id else None
        child = self.store.get_child(state["child_id"]) if state and state.get("child_id") else None
        return child.label if child else None

    def _too_few_breaths(self, channel, sender_id, state, pending: str, counted: float) -> list[Reply]:
        """A counted breathing rate below the bottom of the range: answered as an emergency.

        Said with the emergency wording already in the rulebook, rather than a new line, so a
        child whose parent typed "0" and one whose parent typed "not breathing" are told the
        same thing in the same words, in Urdu as well as English.
        """
        block = self.engine.rules.get("emergency", {})
        detail = f"{state.get('assessment_id')} {pending} counted {counted:g}"
        self.store.audit("too_few_breaths", channel=channel, sender_id=sender_id, detail=detail)
        self._alert(
            "emergency",
            "Emergency: a breathing rate below the countable range",
            channel,
            sender_id,
            state,
            level="bad",
            key=f"emergency:{state.get('assessment_id')}",
        )
        name = self._name_now(channel, sender_id)
        self._close_as_emergency(channel, sender_id)
        self.store.clear_conversation(channel, sender_id)
        why = self.engine.rules["result"]["too_few_breaths"].format(name=name or "your child")
        return [_emergency_result(self.engine, name, [why], list(block.get("extra", [])))]

    def _liability(self) -> str:
        """The short liability line said on every result (the result footer)."""
        return self.engine.rules.get("result", {}).get("footer", "")

    def _injury(self, channel, sender_id, state, text) -> list[Reply] | None:
        """An injury, burn, bite, poisoning or swallowed object in the first message: an
        emergency at once, with no questions. The parent's words are kept on
        the assessment for staff, who are alerted as for any emergency."""
        block = self.engine.rules.get("injury")
        quote = _out_of_scope_quote(text, block["words"], 80) if block else None
        if not quote:
            return None
        self.store.audit("injury_emergency", channel=channel, sender_id=sender_id, detail=quote)
        self._alert(
            "emergency",
            "Emergency: an injury in the first message",
            channel,
            sender_id,
            state,
            level="bad",
            key=f"emergency:{state.get('assessment_id')}",
        )
        name = self._name_now(channel, sender_id)
        self._close_as_emergency(channel, sender_id)
        self.store.clear_conversation(channel, sender_id)
        why = self.engine.rules["result"]["you_told_us"].format(quote=quote)
        return [_emergency_result(self.engine, name, [why])]

    def _access(self, channel: str, sender_id: str, text: str) -> list[Reply] | None:
        """None means carry on. Anything else is the whole reply."""
        if not self.require_enrolment:
            return None

        record = self.store.enrolment(sender_id)
        state = acc.state_of(record)

        if state in (acc.ACTIVE, acc.AWAITING_OTP) and hasattr(self.store, "child_access"):
            # Children's own codes (src/shalamar/child_codes.py): those children can now be checked.
            if child_codes.codes_in(text) and (locked := self._codes_locked(channel, sender_id)):
                return locked
            got = self._child_codes(channel, sender_id, text, record, state)
            if got is not None:
                return got

        if state == acc.ACTIVE:
            return None if self._consented(record) else self._consent(channel, sender_id, text)

        if state == acc.AWAITING_OTP:
            # Only a child's own code lets a number in (checked above): there is no family code.
            # Before a language is chosen, so in English and Urdu together.
            if acc.looks_like_code(text):
                if locked := self._codes_locked(channel, sender_id):
                    return locked
                self._code_was_wrong(channel, sender_id, 1)
                return [Reply("question", acc.WRONG_CODE)]
            if any(c.isdigit() for c in text or ""):
                # Meant as a code but not one ("4444", "3838h"): told it is wrong, but not counted
                # as a try, since it cannot be anyone's code.
                return [Reply("question", acc.WRONG_CODE)]
            return [Reply("question", acc.SEND_CODE)]

        # unknown or switched off - the same reply either way, so that a
        # stranger cannot learn whether a number is registered.
        self.store.audit("access_denied", channel=channel, sender_id=sender_id, detail=state)
        return [
            Reply(
                "note", "This chatbot is currently available only to Shalamar patients who have been registered for it."
            ),
            Reply(
                "note",
                "If your child is unwell, please call Shalamar on "
                "042-111-205-205 or come in to be seen: "
                "Shalimar Link Road, Lahore.",
            ),
        ]

    # ---- guessing a code ----------------------------------------------------------------------
    # A six-digit code is one in a million, which is only safe while a number gets a few tries.
    # So a number stops after five wrong codes: otherwise a number that knew a registered
    # family's phone could work through every code.
    #
    # Only code attempts are refused. A family already answering questions about a sick child is
    # never interrupted by this.

    def _codes_locked(self, channel, sender_id) -> list[Reply] | None:
        """The reply for a number that has run out of tries, or None while it still has some."""
        if not hasattr(self.store, "family_signin"):
            return None
        if not auth.is_locked(self.store.family_signin(sender_id)):
            return None
        self.store.audit("access_code_locked", channel=channel, sender_id=sender_id)
        return [Reply("note", acc.TOO_MANY_TRIES)]

    def _code_was_wrong(self, channel, sender_id, wrong: int, detail: str = "") -> None:
        """Count wrong codes against this number, and stop it trying once it has had five."""
        self.store.audit("access_code_rejected", channel=channel, sender_id=sender_id, detail=detail)
        if not hasattr(self.store, "family_signin"):
            return
        gate = self.store.family_signin(sender_id)
        failures = int(gate["failures"]) + wrong
        locked = auth.lock_until() if failures >= acc.MAX_CODE_TRIES else None
        self.store.set_family_signin(sender_id, 0 if locked else failures, locked)

    def _code_was_right(self, sender_id) -> None:
        """A right code clears the count: a family who mistyped twice starts over."""
        if hasattr(self.store, "family_signin"):
            self.store.set_family_signin(sender_id, 0, None)

    def _child_codes(self, channel, sender_id, text, record, access_state) -> list[Reply] | None:
        """A message that is only codes: one child's, or several at once (a family with more than
        one child sends them together). Each right one unlocks its child. Sent mid-check, the
        family is asked whether to finish the check under way or switch. None: not codes, or a
        single code that is no child's."""
        codes = child_codes.codes_in(text)
        if not codes:
            return None
        block = self.engine.rules["child_codes"]
        kids, patients, wrong = [], [], 0
        for code in codes:
            kid = child_codes.match(self.store, sender_id, code)
            if kid is not None:
                child_codes.accept(self.store, sender_id, kid, channel)
                kids.append(kid)
            elif hasattr(self.store, "patients_for") and (
                patient := programmes.match_code(self.store, sender_id, code)
            ):
                # A diabetes patient's own code (src/shalamar/programmes.py).
                programmes.accept_code(self.store, sender_id, patient, channel)
                patients.append(patient)
            else:
                wrong += 1
        if len(codes) == 1 and not kids and not patients:
            # Not this family's code, and nothing else in the message: it still counts as a try,
            # or a stranger could sift the whole million one code at a time.
            self._code_was_wrong(channel, sender_id, 1, "1 of 1")
            state = self.store.get_conversation(channel, sender_id)
            if access_state == acc.ACTIVE and state and state.get("stage") in ("asking", "harm_check", "opening"):
                # In the middle of a check a code is not an answer (found on a phone test: two
                # codes at the harm question were read as "unclear twice", so an emergency).
                return [Reply("note", acc.WRONG_CODE), *self._carry_on(channel, sender_id, state)]
            return None
        if kids or patients:
            self._code_was_right(sender_id)
        if wrong:
            self._code_was_wrong(channel, sender_id, wrong, f"{wrong} of {len(codes)}")
        replies = []
        if len(kids) > 1:
            replies.append(Reply("note", block["accepted_many"].format(names=_join([k.label for k in kids]))))
        if wrong:
            replies.append(Reply("note", block["wrong_one"] if wrong == 1 else block["wrong_many"].format(n=wrong)))
        if not kids and not patients:
            return replies
        if not self._consented(self.store.enrolment(sender_id)):
            return replies + self._ask_consent(channel, sender_id)
        if not kids:
            return replies  # a patient's code only: the menu follows (src/shalamar/router.py)
        state = self.store.get_conversation(channel, sender_id)
        current = state.get("child_id") if state and state.get("stage") in ("asking", "immunisation") else None
        new = next((k for k in kids if k.id != current), None)
        if state and current and new:
            # Mid-check: the family chooses, rather than losing the check under way (it used to jump).
            child = self.store.get_child(current)
            self.store.save_conversation(
                channel, sender_id, stage="switch", paused_stage=state["stage"], pending_change={"switch_to": new.id}
            )
            options = [{"id": "finish", "label": block["finish"]}, {"id": "switch", "label": block["switch"]}]
            text = block["mid_check"].format(new=new.label, current=child.label if child else "your child")
            wrong_notes = [r for r in replies if not (r.text or "").startswith(("Code accepted", "Codes accepted"))]
            return [*wrong_notes, Reply("choice", text, {"options": options})]
        if len(kids) == 1:
            return replies + self._opening_for(channel, sender_id, kids[0].id)
        return replies + self._opening_lines(channel, sender_id)

    def _switch(self, channel, sender_id, state, text) -> list[Reply]:
        """Their answer to "finish the check under way first, or switch to the child whose code
        they just sent?"."""
        block = self.engine.rules["child_codes"]
        new = self.store.get_child((state.get("pending_change") or {}).get("switch_to", ""))
        child = self.store.get_child(state["child_id"]) if state.get("child_id") else None
        names = {"new": new.label if new else "your other child", "current": child.label if child else "your child"}
        choice = _tidy(text)
        if new is not None and choice in _SWITCH_WORDS:
            self.store.audit(
                "switched_child",
                channel=channel,
                sender_id=sender_id,
                child_id=new.id,
                detail=state.get("assessment_id") or "",
            )
            return [Reply("note", block["switching"].format(**names)), *self._opening_for(channel, sender_id, new.id)]
        if new is None or choice in _FINISH_WORDS:
            back = state.get("paused_stage") or "asking"
            self.store.save_conversation(channel, sender_id, stage=back, paused_stage=None, pending_change=None)
            note = Reply("note", block["finishing"].format(**names))
            pending = state.get("pending")
            if back == "asking" and pending:
                return [note, *self._ask(pending, None)]
            return [note, *self._next(channel, sender_id)]
        options = [{"id": "finish", "label": block["finish"]}, {"id": "switch", "label": block["switch"]}]
        return [Reply("choice", block["mid_check"].format(**names), {"options": options})]

    def _locked_note(self, sender_id: str, child_id: str | None) -> list[Reply]:
        """At the end of a check: the family's other children who cannot be checked yet, and how
        to unlock them (their own code)."""
        if not self.require_enrolment or not hasattr(self.store, "child_access"):
            return []
        waiting = child_codes.locked(self.store, sender_id, but=child_id)
        if not waiting:
            return []
        block = self.engine.rules["child_codes"]
        if len(waiting) == 1:
            return [Reply("note", block["locked_one"].format(name=waiting[0].label))]
        return [Reply("note", block["locked_many"].format(names=_join([k.label for k in waiting])))]

    # ------------------------------------------------------------------
    # One-time pilot consent, after the code (tap buttons, nothing to type)
    # ------------------------------------------------------------------
    @staticmethod
    def _consented(record) -> bool:
        return bool(record) and record.get("consent") == "agreed"

    def _paediatrics_off(self, sender_id: str) -> bool:
        """A number registered for other programmes only (diabetes): no child to check."""
        listed = getattr(self.store, "programmes", None)
        return bool(self.require_enrolment and listed and programmes.PAEDIATRICS not in listed(sender_id))

    def _consent_block(self, sender_id: str) -> dict:
        """The consent's words: about the child, or, for a number registered for diabetes only,
        about the patient (src/shalamar/programmes.py)."""
        block = self.engine.rules["consent"]
        return {**block, **programmes.CONSENT_DIABETES} if self._paediatrics_off(sender_id) else block

    def _ask_consent(self, channel, sender_id) -> list[Reply]:
        """The consent, short and in the family's own language: the language is asked first
        (the consent in English and Urdu together was too much to read)."""
        self.store.clear_conversation(channel, sender_id)
        if self._needs_language(sender_id):
            return [self._ask_language(channel, sender_id)]
        block = self._consent_block(sender_id)
        self.store.save_conversation(channel, sender_id, stage="consent")
        options = [
            urdu.button({"id": "agree", "label": block["agree"]}, _LANGUAGE.get()),
            urdu.button({"id": "decline", "label": block["decline"]}, _LANGUAGE.get()),
        ]
        return [Reply("choice", block["text"], {"options": options})]

    def _consent(self, channel, sender_id, text) -> list[Reply]:
        state = self.store.get_conversation(channel, sender_id)
        if state and state.get("stage") == "language":
            # Asked before the consent: the answer leads on to it.
            return self._language_answer(channel, sender_id, state, text)
        if not state or state.get("stage") != "consent":
            return self._ask_consent(channel, sender_id)
        block = self._consent_block(sender_id)
        if (language := _wants_language(text)) is not None:
            # "urdu" / "english" typed at the consent: asked again, in that language (found on a
            # phone test: it used to be asked again in the old one).
            return [*self._switch_language(channel, sender_id, language), *self._ask_consent(channel, sender_id)]
        t = text.strip().lower().replace("’", "'")
        if t in ("1", "agree", "i agree", "yes", "ok", "okay", block["agree"].lower(), *_AGREE_WORDS):
            self.store.set_consent(sender_id, "agreed")
            self.store.audit("consent_given", channel=channel, sender_id=sender_id)
            # The thanks says what the chatbot is, so the usual opening line is not repeated.
            thanks = Reply("note", block["thanks"])
            if self._paediatrics_off(sender_id):
                # Diabetes only: the shared menu follows (src/shalamar/router.py).
                self.store.clear_conversation(channel, sender_id)
                return [thanks]
            return [thanks, *self._begin(channel, sender_id)]
        if t in (
            "2",
            "decline",
            "no",
            "i do not agree",
            "i don't agree",
            "dont agree",
            "don't agree",
            block["decline"].lower(),
            *_DECLINE_WORDS,
        ):
            self.store.set_consent(sender_id, "declined")
            self.store.audit("consent_declined", channel=channel, sender_id=sender_id)
            self.store.clear_conversation(channel, sender_id)
            return [Reply("note", block["declined"])]
        return self._ask_consent(channel, sender_id)

    def greeting(self, channel: str, sender_id: str) -> list[Reply]:
        """Opening lines plus whatever the first question turns out to be."""
        if self.paused_all() or self.stopped(channel, sender_id):
            return []
        if self.require_enrolment:
            # A number that has not sent its code (or agreed) yet is not greeted: like on
            # WhatsApp, its first message is the code, and the reply to that says the rest.
            record = self.store.enrolment(sender_id)
            if acc.state_of(record) != acc.ACTIVE or not self._consented(record):
                return []
        replies = self._opening_lines(channel, sender_id)
        self._log(channel, sender_id, None, replies)
        return replies

    def welcome(self, channel: str, sender_id: str) -> list[Reply]:
        """The first lines in an app the family signed in to (src/shalamar/family_app.py), where
        the code was checked at sign-in rather than typed into the chat: the one-time pilot
        consent if it has not been given yet, otherwise the greeting."""
        if self.paused_all() or self.stopped(channel, sender_id):
            return []
        if self.require_enrolment:
            record = self.store.enrolment(sender_id)
            if acc.state_of(record) != acc.ACTIVE:
                return []
            if not self._consented(record):
                replies = self._ask_consent(channel, sender_id)
                self._log(channel, sender_id, None, replies)
                return replies
        return self.greeting(channel, sender_id)

    def _opening_lines(self, channel: str, sender_id: str, *, language: bool = False) -> list[Reply]:
        """The greeting without recording it: for replies that handle() records itself
        (after the code, after consent), so the record does not hold it twice. Right after
        consent (`language`), a family not yet asked is asked which language they prefer."""
        intro = Reply("note", "I work out how urgently your child needs to be seen. I do not diagnose.")
        if language and self._needs_language(sender_id):
            return [intro, self._ask_language(channel, sender_id)]
        return [intro, *self._begin(channel, sender_id)]

    def _opening_for(self, channel: str, sender_id: str, child_id: str) -> list[Reply]:
        """The opening lines when the family's code named the child: straight into that child's check."""
        drop = getattr(self.store, "discard_unattached", None)
        if drop:
            drop(channel, sender_id)
        self.store.clear_conversation(channel, sender_id)
        return [
            Reply("note", "I work out how urgently your child needs to be seen. I do not diagnose."),
            *self._start_for(channel, sender_id, child_id),
        ]

    # ------------------------------------------------------------------
    # The family's language, asked once: right after they agree to the pilot
    # ------------------------------------------------------------------
    def _needs_language(self, sender_id: str) -> bool:
        chosen = getattr(self.store, "family_language", None)
        return chosen is not None and self.require_enrolment and chosen(sender_id) is None

    def _ask_language(self, channel: str, sender_id: str, child_id: str | None = None) -> Reply:
        block = self.engine.rules["language"]
        self.store.save_conversation(channel, sender_id, stage="language", child_id=child_id)
        options = [{"id": o["id"], "label": o["label"]} for o in block["options"]]
        # The hint goes with the question, as it does for the voice notes: this is the one
        # moment a family is certainly reading English, so it is the one chance to tell them
        # the words that change it back.
        # Asked before the family has chosen, so the question is in both languages (as the
        # consent is); the hint stays in English, the words it names are English.
        question = block["question"]
        in_urdu = urdu.say(question, "ur")
        if in_urdu != question:
            question = f"{question}\n{in_urdu}"
        data: dict = {"options": options}
        # Read aloud in Urdu with it, for a parent who cannot read the question: asked before
        # any choice, so whatever the voice-note setting.
        if sound := voice.recording("voice.language", "ur"):
            data["audio"] = sound
        return Reply("choice", f"{question}\n\n{block['explain']}", data)

    def _language_answer(self, channel: str, sender_id: str, state: dict, text: str) -> list[Reply]:
        """Kept, and used from the next message on: the questions and buttons in Urdu for a
        family who chose it. A language marked `developing` is told it is still coming."""
        block = self.engine.rules["language"]
        t = _tidy(text)
        picked = next(
            (o for o in block["options"] if t in (o["id"], _tidy(o["label"]), *[_tidy(w) for w in o["words"]])),
            None,
        )
        if picked is None:
            return [Reply("note", block["retry"]), self._ask_language(channel, sender_id, state.get("child_id"))]
        self.store.set_family_language(sender_id, picked["id"])
        self.store.audit("language_chosen", channel=channel, sender_id=sender_id, detail=picked["id"])
        _LANGUAGE.set(picked["id"])
        replies = []
        if picked.get("developing"):
            replies.append(Reply("note", block["under_development"].format(language=picked["name"])))
        # Voice notes are on from here for a language with recordings: said once, itself read aloud.
        reads = self._reads_aloud(sender_id)
        _READ_ALOUD.set(reads)
        if reads:
            said: dict = {}
            if sound := voice.recording("voice.on", picked["id"]):
                said["audio"] = sound
            replies.append(Reply("note", self.engine.rules["read_aloud"]["on_by_default"], said))
        child_id = state.get("child_id")
        if self.require_enrolment and not self._consented(self.store.enrolment(sender_id)):
            return replies + self._ask_consent(channel, sender_id)
        return replies + self._after_language(channel, sender_id, child_id)

    def _after_language(self, channel: str, sender_id: str, child_id: str | None) -> list[Reply]:
        """On into the check, once everything about how we speak to this family is settled."""
        if child_id:
            self.store.clear_conversation(channel, sender_id)
            return self._start_for(channel, sender_id, child_id)
        return self._begin(channel, sender_id)

    def _switch_language(self, channel: str, sender_id: str, language: str) -> list[Reply]:
        """ "urdu" / "english", at any point, like the voice words.

        Only how we write to the family changes: the check they are in the middle of, their
        children and everything on the record stay as they are. The reply is rendered in the
        new language, because urdu.for_family reads the stored language after this has set it.
        """
        block = self.engine.rules["language"]
        picked = next((o for o in block["options"] if o["id"] == language), None)
        if picked is None:
            return []
        self.store.set_family_language(sender_id, language)
        self.store.audit("language_switched", channel=channel, sender_id=sender_id, detail=language)
        _LANGUAGE.set(language)
        # The voice notes only exist in some languages: a family with them on who moves to a
        # language we have no recordings for gets the text, and keeps the setting for later.
        _READ_ALOUD.set(self._reads_aloud(sender_id))
        return [Reply("note", block["switched"].format(language=picked["in_this"]))]

    def _carry_on(self, channel: str, sender_id: str, state: dict | None) -> list[Reply]:
        """After "urdu" / "english": the chatbot speaks next, in the new language, so the parent
        is not left waiting. With no check under way, one starts; in the middle of one, the
        question on screen is asked again."""
        if state is None or state["stage"] == "done":
            if state is not None:
                self.store.clear_conversation(channel, sender_id)
            return self._begin(channel, sender_id)
        stage = state["stage"]
        if stage == "asking" and state.get("pending"):
            return self._ask(state["pending"], None)
        if stage == "harm_check":
            return [self._harm_question()]
        if stage == "opening":
            name = self._name_now(channel, sender_id) or "your child"
            return [Reply("question", f"What has brought you here about {name} today?")]
        return []

    def _switch_voice(self, channel: str, sender_id: str, wanted: bool) -> list[Reply]:
        """ "voice off" / "voice on", at any point. A parent has no settings screen on WhatsApp,
        so the words are the switch, and the reply says the other one."""
        block = self.engine.rules["read_aloud"]
        self.store.set_family_read_aloud(sender_id, wanted)
        self.store.audit("read_aloud_switched", channel=channel, sender_id=sender_id, detail="on" if wanted else "off")
        _READ_ALOUD.set(wanted and voice.spoken(_LANGUAGE.get()))
        return [Reply("note", block["turned_on" if wanted else "turned_off"])]

    def _usable(self, kids: list) -> list:
        """The children the family may check now: a child whose own code has not been accepted
        yet is not offered (src/shalamar/child_codes.py). Without enrolment (development, where any
        number may use the chatbot) there are no codes, so every child is offered."""
        if not self.require_enrolment or not hasattr(self.store, "child_usable"):
            return kids
        return child_codes.usable(self.store, kids)

    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------
    def _begin(self, channel: str, sender_id: str) -> list[Reply]:
        # Anything said before an earlier start that never reached a child
        # belongs to no assessment; without this it was carried into the
        # next one (a greeting appeared twice in a chat).
        drop = getattr(self.store, "discard_unattached", None)
        if drop:
            drop(channel, sender_id)
        household = self.store.household_for(channel, sender_id)
        everyone = self.store.children(household)
        kids = self._usable(everyone)
        self.store.clear_conversation(channel, sender_id)

        if everyone and not kids:
            # Every child on the list still has a code waiting: the code names the child.
            return [Reply("question", "Send the code Shalamar gave you for your child to start.")]

        if not kids and self.require_enrolment:
            # A registered number with no child on the list: only Shalamar adds children.
            return self._not_on_record(channel, sender_id)

        if not kids:
            # Nobody on file yet. A parent messaging about a sick child should
            # be able to say what is wrong before being asked to register
            # anything - the name is needed to file the assessment, not to
            # begin it, so it is collected once we are already helping.
            self.store.save_conversation(channel, sender_id, stage="describe")
            return [Reply("question", "What is the problem?")]

        self.store.save_conversation(channel, sender_id, stage="identify")
        return [self._who_prompt(kids)]

    def _who_prompt(self, kids) -> Reply:
        """Only the children Shalamar registered are offered. With one, the question
        is a yes/no confirmation; "No" (or typing "someone else") is told that only
        registered children can be checked."""
        if len(kids) == 1:
            k = kids[0]
            return Reply(
                "choice",
                f"Is this about {self._describe(k)}?",
                {"options": [{"id": k.id, "label": "Yes"}, {"id": CHOICE_OTHER, "label": "No"}]},
            )
        options = [{"id": k.id, "label": self._describe(k)} for k in kids]
        return Reply("choice", "Who is this about?", {"options": options})

    def _not_on_record(self, channel, sender_id) -> list[Reply]:
        """A child Shalamar has not registered for the chatbot. Families
        cannot add children themselves - only Shalamar can, on the staff
        portal - so this child is not assessed: they
        are told to come in today, or call to have the child added."""
        self.store.audit("child_not_on_record", channel=channel, sender_id=sender_id)
        self.store.clear_conversation(channel, sender_id)
        return [
            Reply(
                "note",
                "This chatbot can only check children Shalamar has registered. "
                "Please bring them to Shalamar to be seen today, or call "
                "042-111-205-205 to have them added.",
            )
        ]

    def _describe(self, child) -> str:
        age = child.age_months()
        if age is None:
            return child.label
        if age < 1:
            weeks = max(1, round(age * 30.4 / 7))
            return f"{child.label} ({weeks} {'week' if weeks == 1 else 'weeks'})"
        if age < 24:
            months = round(age)
            return f"{child.label} ({months} {'month' if months == 1 else 'months'})"
        return f"{child.label} ({int(age // 12)} years)"

    def _identify(self, channel, sender_id, state, text) -> list[Reply]:
        household = self.store.household_for(channel, sender_id)
        kids = self._usable(self.store.children(household))
        picked = self._match_child(kids, text)

        if picked == CHOICE_OTHER:
            return self._someone_else(channel, sender_id)

        if picked is None:
            # A greeting is not a failed answer. Re-offer the list without
            # correcting someone who was only saying hello.
            if _is_greeting(text):
                return [self._who_prompt(kids)]
            if child_codes.codes_in(text):
                # A six-digit code that is no child's (a right one was taken before this).
                return [Reply("note", acc.WRONG_CODE), self._who_prompt(kids)]
            return [Reply("note", "Sorry, I did not catch which child that was."), self._who_prompt(kids)]

        return self._start_for(channel, sender_id, picked)

    def _someone_else(self, channel, sender_id) -> list[Reply]:
        """Not one of the children offered: told only registered children can be checked, or, where
        families may add children, asked for the name."""
        if self.require_enrolment:
            return self._not_on_record(channel, sender_id)
        self.store.save_conversation(channel, sender_id, stage="naming")
        return [Reply("question", "What is the child's name?")]

    def _match_child(self, kids, text: str):
        """Accept a number from the list, a name, or a request for someone else."""
        t = text.strip().lower()
        if not t:
            return None
        if t in {
            "someone else",
            "other",
            "another",
            "another child",
            "new",
            "someone new",
            "add a new child",
            "add new child",
            "new child",
            "add child",
            "add",
            CHOICE_OTHER,
        }:
            return CHOICE_OTHER
        # "Is this about Ayesha?" answered yes or no.
        if len(kids) == 1:
            said, understood = parse_answer({"type": "bool", "polarity": "yes"}, text)
            if understood and said is True:
                return kids[0].id
            if understood and said is False:
                return CHOICE_OTHER
        if t.isdigit():
            i = int(t) - 1
            if 0 <= i < len(kids):
                return kids[i].id
            if i == len(kids):
                return CHOICE_OTHER
            return None
        for k in kids:
            if k.id == text or k.label.lower() == t:
                return k.id
        # Part of a name, but not a greeting or a short word: "hi" is not Hira, "no" is not Noor.
        if _is_greeting(text) or len(t) < 3:
            return None
        matches = [k for k in kids if t in k.label.lower() or k.label.lower() in t]
        return matches[0].id if len(matches) == 1 else None

    def _describe_first(self, channel, sender_id, state, text) -> list[Reply]:
        """Hold what the parent said until there is a child to file it against."""
        if not text.strip() or _is_greeting(text):
            # "Hi" is how a conversation opens, not what is wrong with the
            # child. Storing it as the description meant it was later read
            # for symptoms and found to contain none.
            return [Reply("question", "What is the problem?")]

        # A first-person account of symptoms, with no child mentioned. Could
        # be an adult about themselves, or an older child - either is outside
        # a guideline written for 2 to 59 months. Ask rather than assess the
        # wrong person.
        if spk.needs_clarifying(text):
            self.store.save_conversation(channel, sender_id, stage="confirm_subject", opening_text=text)
            return [
                Reply(
                    "choice",
                    "Before I go on - is this about a child in your care, or about you?",
                    {"options": [{"id": "child", "label": "A child"}, {"id": "self", "label": "It is about me"}]},
                )
            ]

        self.store.save_conversation(channel, sender_id, stage="naming", opening_text=text)
        return [Reply("question", "What is your child's name?")]

    def _confirm_subject(self, channel, sender_id, state, text) -> list[Reply]:
        answer = spk.read_answer(text)

        if answer == spk.SELF:
            self.store.audit("out_of_scope_adult", channel=channel, sender_id=sender_id)
            self.store.clear_conversation(channel, sender_id)
            return [
                Reply(
                    "note",
                    "This assessment only covers children under 5, so it is not the right tool for your own symptoms.",
                ),
                Reply(
                    "note",
                    "Please see a doctor at Shalamar. If you feel very unwell, go to Shalamar emergency now or call 1122.",
                ),
            ]

        if answer == spk.PARENT:
            self.store.save_conversation(channel, sender_id, stage="naming", speaker=spk.PARENT)
            return [Reply("question", "What is the child's name?")]

        return [
            Reply(
                "choice",
                "Sorry - is this about a child, or about you?",
                {"options": [{"id": "child", "label": "A child"}, {"id": "self", "label": "It is about me"}]},
            )
        ]

    def _name_child(self, channel, sender_id, state, text) -> list[Reply]:
        label = text.strip()[:40]
        if not _plausible_name(label):
            return [
                Reply("note", "I need a name to keep their assessments together."),
                Reply("question", "What should I call them?"),
            ]
        household = self.store.household_for(channel, sender_id)
        child = self.store.add_child(household, label)
        self.store.audit("registered_child", channel=channel, sender_id=sender_id, child_id=child.id, detail=label)
        self.store.save_conversation(channel, sender_id, child_id=child.id, stage="aging")
        return [Reply("question", f"How old is {label}? You can say it in months or years.")]

    def _aged(self, channel, sender_id, state, child_id, months) -> list[Reply]:
        """The age is in: straight to the check."""
        return self._start_for(channel, sender_id, child_id, returning=False)

    def _age_child(self, channel, sender_id, state, text) -> list[Reply]:
        spec = self.engine.signs["age_months"]
        value, understood = parse_answer(spec, text)
        child = self._child(state["child_id"])

        if value is AMBIGUOUS_AGE:
            self.store.save_conversation(channel, sender_id, pending_age=parse_age(text).months)
            # Guessing here is the dangerous option. Reading "3" as months
            # when years were meant raises the fast-breathing threshold from
            # 40 to 50 and can hide a pneumonia, so we ask instead.
            return [Reply("question", f"Is {child.label} {text.strip()} months old, or {text.strip()} years old?")]

        if (not understood or value is None) and state.get("pending_age") is not None:
            # They answered the unit on its own ("years"), which is a perfectly
            # normal reply to "months or years?". Pair it with the number we
            # already have rather than making them type it again.
            unit = _bare_unit(text)
            if unit:
                months = state["pending_age"] * MONTHS_PER_UNIT[unit]
                self.store.save_conversation(channel, sender_id, pending_age=None)
                value, understood = round(months, 2), True

        if understood and value is not None and not parse_age(text).unit_given:
            # They gave a bare number and we took it as months. Say so, so a
            # parent who meant years sees the mistake rather than being
            # assessed against the wrong thresholds.
            self.store.db.execute(
                "UPDATE child SET age_months_recorded=?, age_recorded_at=? WHERE id=?", (value, clock.stamp(), child.id)
            )
            self.store.db.commit()
            note = Reply("note", f"Taking that as {describe(value)} old - say so if that is wrong.")
            return [note, *self._aged(channel, sender_id, state, child.id, value)]

        if not understood or value is None:
            return [
                Reply("note", "I need an age to assess a child safely."),
                Reply("question", f"How old is {child.label}? Weeks, months or years is fine."),
            ]

        if value >= MAX_AGE_MONTHS:
            return self._too_old(channel, sender_id, child)
        self.store.db.execute(
            "UPDATE child SET age_months_recorded=?, age_recorded_at=? WHERE id=?",
            (value, clock.stamp(), child.id),
        )
        self.store.db.commit()
        return self._aged(channel, sender_id, state, child.id, value)

    def _too_old(self, channel, sender_id, child) -> list[Reply]:
        """A child aged 5 or over: outside the guideline, so no check. Staff are told, as the
        family may still need a call and the child's record may need updating."""
        self.store.clear_conversation(channel, sender_id)
        self.store.audit("too_old", channel=channel, sender_id=sender_id, child_id=child.id)
        self._alert(
            "too_old",
            "A child aged 5 or over was brought to the chatbot, which covers under-5s only",
            channel,
            sender_id,
            None,
            child_id=child.id,
            key=f"too_old:{child.id}:{datetime.now(UTC):%Y%m%d}",
        )
        return [
            Reply(
                "note",
                f"This assessment follows a guideline written for "
                f"children under 5, and {child.label} is older than "
                f"that, so it would not be the right tool here.",
            ),
            Reply(
                "note",
                f"Please bring {child.label} to Shalamar to be seen. If something seems urgent, go to Shalamar "
                "emergency now or call 1122.",
            ),
        ]

    def _start_for(self, channel, sender_id, child_id, *, returning=True) -> list[Reply]:
        """A child is settled; open an assessment and carry forward what we may."""
        child = self._child(child_id)
        age_now = child.age_months()
        if (age_now is not None and age_now >= MAX_AGE_MONTHS) or _fifth_birthday_passed(child.dob):
            # A registered child who has since turned 5: the age limit was once
            # checked only when an age was typed, so they went through a normal check.
            return self._too_old(channel, sender_id, child)
        assessment = self.store.start_assessment(child_id)
        self.store.audit(
            "started_assessment", channel=channel, sender_id=sender_id, child_id=child_id, detail=assessment.id
        )
        self.store.save_conversation(
            channel,
            sender_id,
            child_id=child_id,
            assessment_id=assessment.id,
            stage="opening",
            pending=None,
            retried=set(),
        )

        replies: list[Reply] = []
        age = child.age_months()
        if age is not None:
            # Carried, not re-asked. Recomputed from the record so a child who
            # has since crossed an age threshold is banded correctly.
            self.store.record_fact(assessment.id, "age_months", round(age, 1), "carried")
            if age < 2:
                # Under 2 months: outside what this chatbot covers, and always an emergency. Told
                # at once, without first asking what has brought them here.
                self.store.save_conversation(channel, sender_id, stage="asking", opening_text="")
                return replies + self._next(channel, sender_id)

        held = (self.store.get_conversation(channel, sender_id) or {}).get("opening_text", "")
        if held:
            # The parent already told us why they are here. Do not ask again.
            self.store.save_conversation(channel, sender_id, stage="opening", opening_text="")
            return replies + self._opening(
                channel,
                sender_id,
                self.store.get_conversation(channel, sender_id),
                held,
            )

        replies.append(Reply("question", f"What has brought you here about {child.label} today?"))
        return replies

    # ------------------------------------------------------------------
    # Assessment
    # ------------------------------------------------------------------
    def _facts(self, assessment_id: str) -> dict:
        import json

        rows = self.store.db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (assessment_id,)).fetchall()
        return {r["name"]: json.loads(r["value"]) for r in rows}

    def _opening(self, channel, sender_id, state, text) -> list[Reply]:
        """The parent's own words about what is wrong. Recorded as the presenting complaint and shown to
        staff, and never part of the result: nothing is taken from
        them, so every question is asked and the answers alone decide. The one
        exception: words that mention measles or travel open those
        questions, which are otherwise not asked; they can add questions, never skip one."""
        aid = state["assessment_id"]
        child = self.store.get_child(state.get("child_id")) if state.get("child_id") else None

        # A bare "No" here, with nothing said yet, is nearly always a late answer to "Is this about
        # [child]?" (a WhatsApp reply quoting it, sent after the opening question).
        # Check rather than guess: ask that again. "No" is then treated as at that question (only
        # registered children can be checked); "Yes" goes back to the opening question.
        if "opening:confirm" in state["retried"] and child:
            picked = self._match_child([child], text)
            state["retried"] = state["retried"] - {"opening:confirm"}
            self.store.save_conversation(channel, sender_id, retried=state["retried"])
            if picked == CHOICE_OTHER:
                return self._someone_else(channel, sender_id)
            if picked == child.id:
                return [Reply("question", f"What has brought you here about {child.label} today?")]
        elif (
            child
            and not self.store.parent_words(aid)
            and _yes_no(text) is False
            and not (_HEALTH_WORDS.search(_tidy(text)) or said_symptoms(self.engine, text))
        ):
            self.store.save_conversation(channel, sender_id, retried=state["retried"] | {"opening:confirm"})
            return [self._who_prompt([child])]

        self.store.add_parent_words(aid, text)
        if injury := self._injury(channel, sender_id, state, text):
            return injury

        # Nothing about the child's health in it ("its raining", "hi", or text
        # trying to give the chatbot instructions): bring the parent back to the
        # point once, so the case has their description. A second message goes
        # ahead either way, so a parent who cannot put it into words still gets
        # every question.
        heard = said_symptoms(self.engine, text) or _HEALTH_WORDS.search(_tidy(text)) or self._other_problem(text)
        if not heard and "opening:asked" not in state["retried"]:
            name = child.label if child else "your child"
            self.store.save_conversation(channel, sender_id, retried=state["retried"] | {"opening:asked"})
            self.store.audit("off_topic", channel=channel, sender_id=sender_id, detail=aid)
            return [
                Reply(
                    "question",
                    f"I can only help with {name}'s health. What is worrying you about "
                    f"{name} today? For example: fever, cough, loose motions, ear pain, "
                    f"or not feeding well.",
                )
            ]

        # Nothing in the parent's words that the chatbot knows (no symptom it asks about, no
        # problem it knows it cannot assess): ask once whether the child swallowed something
        # harmful or was hurt, so a danger nobody listed ("drank kerosene") is not triaged as
        # an ordinary illness. A yes is an emergency, as an injury in the first message is.
        words = self.store.parent_words(aid)
        harm = self.engine.rules.get("harm_check")
        if (
            harm
            and "harm:asked" not in state["retried"]
            and not names_a_checked_symptom(self.engine, words)
            and not self._other_problem(words)
        ):
            self.store.save_conversation(
                channel, sender_id, stage="harm_check", retried=state["retried"] | {"harm:asked"}
            )
            return [self._harm_question()]
        return self._begin_questions(channel, sender_id, aid)

    def _harm_question(self) -> Reply:
        harm = self.engine.rules["harm_check"]
        return Reply(
            "question",
            harm["question"],
            {"options": [{"id": "yes", "label": harm["option_yes"]}, {"id": "no", "label": harm["option_no"]}]},
        )

    def _harm_answer(self, channel, sender_id, state, text) -> list[Reply]:
        """The answer to "did your child swallow or drink anything harmful, or get hurt?"."""
        harm = self.engine.rules["harm_check"]
        read = _yes_no(text)
        said = read if read in (True, False) else None  # "not sure" or something else: unclear
        if said is None:
            if "harm:retried" in state["retried"]:
                said = True  # still unclear after asking twice: the safe answer
            else:
                self.store.save_conversation(channel, sender_id, retried=state["retried"] | {"harm:retried"})
                return [Reply("note", harm["retry"]), self._harm_question()]
        if said:
            self.store.audit("harm_reported", channel=channel, sender_id=sender_id, detail=state["assessment_id"])
            self._alert(
                "emergency",
                "Emergency: swallowed something harmful or hurt",
                channel,
                sender_id,
                state,
                level="bad",
                key=f"emergency:{state.get('assessment_id')}",
            )
            name = self._name_now(channel, sender_id)
            self._close_as_emergency(channel, sender_id)
            self.store.clear_conversation(channel, sender_id)
            why = harm["why"].format(name=name or "your child")
            return [_emergency_result(self.engine, name, [why])]
        return self._begin_questions(channel, sender_id, state["assessment_id"])

    def _begin_questions(self, channel, sender_id, aid) -> list[Reply]:
        # The one thing the words can do: open questions that are otherwise not asked
        # (measles, travel). Never a skipped question and never an answer.
        for sign, word in opened_by_words(self.engine, self.store.parent_words(aid)).items():
            self.store.record_fact(aid, sign, True, "words", word)
        self.store.save_conversation(channel, sender_id, stage="asking")
        # Something the guideline does not cover (an injury, a burn...): told at once to come in
        # today, and the check still goes on, since such a child can have danger signs too.
        replies: list[Reply] = []
        other = self._other_problem(self.store.parent_words(aid))
        if other and "now" in self.engine.rules.get("out_of_scope", {}):
            replies.insert(0, Reply("advice", self.engine.rules["out_of_scope"]["now"].format(quote=other)))
        return [*replies, *self._next(channel, sender_id)]

    def _asking(self, channel, sender_id, state, text) -> list[Reply]:
        aid, pending = state["assessment_id"], state["pending"]
        if not pending:
            return self._next(channel, sender_id)

        spec = self.engine.signs[pending]

        # "Show picture": the picture, then the same question with the same buttons.
        if _tidy(text) in _PICTURE_WORDS and _picture(spec):
            self.store.audit("picture_shown", channel=channel, sender_id=sender_id, detail=f"{aid} {pending}")
            # Just the picture: the question and its buttons are right above it.
            return [Reply("picture", data={"image": _picture(spec)})]

        # A temperature they cannot measure now ("no", "no thermometer"): not known, and
        # not asked again - "not sure" is the one that is asked once more.
        if spec.get("unit") == "temperature" and _tidy(text) in _NOT_MEASURED:
            self.store.save_conversation(channel, sender_id, retried=state["retried"] | {pending})
            state = self.store.get_conversation(channel, sender_id)
            self.store.audit("not_measured", channel=channel, sender_id=sender_id, detail=f"{aid} {pending}")
            text = "not sure"

        value, understood = parse_answer(spec, text)

        # A count over part of a minute ("20 in 30 seconds") was taken as a full minute, which
        # halves the rate and can hide fast breathing. Asked again with the "count one full
        # minute" line, rather than multiplied: the parent may not have timed it.
        # A nought is never asked again: no way of timing it gives 0 for a breathing child.
        nought = isinstance(value, _OutOfRange) and value.value == 0
        if (
            spec.get("type") == "number"
            and spec.get("retry")
            and not nought
            and _PART_OF_MINUTE.search(text or "")
            and not _FULL_MINUTE.search(text or "")
        ):
            self.store.audit("part_minute_count", channel=channel, sender_id=sender_id, detail=f"{aid} {pending}")
            part: dict[str, Any] = {}
            _aloud(part, f"{pending}.retry")
            return [
                Reply(
                    "instruction", urdu.sign(pending, "retry", " ".join(spec["retry"].split()), _LANGUAGE.get()), part
                ),
                self._question(pending),
            ]

        # A breath count below the bottom of the range. A parent whose child is barely
        # breathing, or not breathing, types a very small number, and answering that with
        # "that does not look right, please check and send it again" argues with the worst
        # news a parent can give and costs minutes.
        #
        # Nought is an emergency at once: no way of counting gives 0 for a child who is
        # breathing. Between 1 and 9 the count is taken again first, because the commonest
        # mistake is timing fifteen or thirty seconds and forgetting to multiply - a child
        # breathing a normal 40 reads as 10 over a quarter of a minute, and one breathing 24
        # reads as 6. Once the parent has been told to count a full minute and still reports
        # under ten, that explanation is gone and it is treated as the emergency it is.
        #
        # The thresholds are ASSUMED. IMNCI gives no lower limit for 2-59 months: it counts
        # fast breathing, not slow, because it assumes a health worker is standing in front
        # of the child.
        if (
            isinstance(value, _OutOfRange)
            and value.value is not None
            and (floor := spec.get("emergency_below")) is not None
            and value.value < floor
        ):
            recount = spec.get("recount_above")
            if recount is not None and value.value > recount and pending not in state["retried"]:
                self.store.save_conversation(channel, sender_id, retried=state["retried"] | {pending})
                self.store.audit(
                    "recount_breaths",
                    channel=channel,
                    sender_id=sender_id,
                    detail=f"{aid} {pending} counted {value.value:g}",
                )
                recount_again: dict[str, Any] = {}
                _aloud(recount_again, f"{pending}.retry")
                return [
                    Reply(
                        "instruction",
                        urdu.sign(pending, "retry", " ".join(spec["retry"].split()), _LANGUAGE.get()),
                        recount_again,
                    ),
                    self._question(pending),
                ]
            return self._too_few_breaths(channel, sender_id, state, pending, value.value)

        # Mentioned, then denied: a parent who wrote "fever" at the start and
        # now taps "No" to the fever question is asked once more, with their
        # own word quoted back. Two different answers to the same thing is
        # exactly where a mis-tap hides.
        key = "recheck:" + pending
        if understood and value is False and key not in state["retried"]:
            word = _mentioned(spec, self._parent_text(aid))
            if word:
                self.store.save_conversation(channel, sender_id, retried=state["retried"] | {key})
                self.store.audit(
                    "rechecked_mention", channel=channel, sender_id=sender_id, detail=f"{aid} {pending} '{word}'"
                )
                return [Reply("note", f'Earlier you mentioned "{word}". Just to confirm:'), *self._ask(pending, None)]

        # One nudge before accepting "not sure" on a check a parent could make.
        # Escalating because they did not know HOW to look is a referral we
        # created ourselves; escalating after they looked is a real one.
        if understood and value is None and spec.get("retry") and pending not in state["retried"]:
            self.store.save_conversation(channel, sender_id, retried=state["retried"] | {pending})
            again: dict[str, Any] = {}
            _aloud(again, f"{pending}.retry")
            return [
                Reply(
                    "instruction",
                    urdu.sign(pending, "retry", " ".join(spec["retry"].split()), _LANGUAGE.get()),
                    again,
                ),
                self._question(pending, image=_picture(spec)),
            ]

        # "Not sure" on a question with a picture: asked once more, with the picture.
        # Never on a danger sign - an unsure danger sign
        # is an emergency at once, and nothing may delay that.
        if (
            understood
            and value is None
            and _picture(spec)
            and pending not in state["retried"]
            and pending not in self._danger_signs()
        ):
            self.store.save_conversation(channel, sender_id, retried=state["retried"] | {pending})
            self.store.audit("picture_after_unsure", channel=channel, sender_id=sender_id, detail=f"{aid} {pending}")
            return [
                Reply("note", self.engine.rules["picture"]["video_unsure" if spec.get("video") else "unsure"]),
                self._question(pending, image=_picture(spec)),
            ]

        if not understood:
            # A sentence instead of an answer: asked again, with how to answer.
            unclear = "unclear:" + pending
            if pending in self._danger_signs() and unclear in state["retried"]:
                # A danger sign answered unclearly twice ("no he is having fits", then
                # something just as mixed) counts as not sure, which for a danger sign is an
                # emergency: a parent is never left going round the same question.
                self.store.audit("unclear_danger_sign", channel=channel, sender_id=sender_id, detail=f"{aid} {pending}")
                self.store.record_fact(aid, pending, None, _asked_source(spec))
                return self._next(channel, sender_id)
            if pending in self._danger_signs():
                self.store.save_conversation(channel, sender_id, retried=state["retried"] | {unclear})
            if isinstance(value, _OutOfRange):
                # They did send a number; it is just not one this question can take. The
                # reply deliberately does NOT quote the range. The bottom of the breath
                # count is 10, and a parent whose child is not breathing types 0: answering
                # that with "I need a number between 10 and 120" argues with the worst news
                # a parent can give.
                hint = "That does not look right for this question. Please check and send it again, or say you are not sure."
            elif spec["type"] == "number":
                hint = "Sorry, I need a number for that one - or just say you are not sure."
            else:
                hint = "Sorry, I did not follow. Please tap an option: Yes, No or Not sure."
            return [Reply("note", hint), self._question(pending)]
        else:
            # Which kind of "asked" this was decides how far it can be relied
            # on. A parent reporting something they can simply see is not the
            # same as a parent performing a technique taught in one message,
            # and the rulebook prices those differently. Recording a bare
            # "asked" here matched no entry in the confidence table, so every
            # answer silently took the default instead - which under-trusted
            # what parents reported and, worse, over-trusted coached checks.
            self.store.record_fact(aid, pending, value, _asked_source(spec))

        return self._next(channel, sender_id)

    def _parent_text(self, aid) -> str:
        """Everything the family wrote in this assessment, from the first message."""
        if not hasattr(self.store, "messages"):
            return ""
        return " ".join(m["text"] or "" for m in self.store.messages(aid) if m["direction"] == "in")

    def _next(self, channel, sender_id) -> list[Reply]:
        state = self._conversation(channel, sender_id)
        aid = state["assessment_id"]
        facts = self._facts(aid)

        sources = self.store.sources(aid)
        interim = self.engine.classify(facts, sources)
        # Stop the moment any single finding is both urgent and certain.
        # The old test was "pink and not escalated", but `escalated` is set
        # by ANY unresolved branch anywhere - so a child already definitively
        # out of scope (a 6-week-old) kept being asked about ears and
        # diarrhoea before being told to go. Certainty on one finding is
        # what settles it; unrelated unknowns are irrelevant once it holds.
        settled = any(f.colour == "pink" and f.certain for f in interim.findings)
        # "Not sure" on a sign that would make this an emergency is one too, and is told at once
        # rather than after the remaining questions.
        settled = settled or self.engine.unsure_emergency(facts)
        if not settled:
            step = next(needed_questions(self.engine, facts), None)
            if step is not None:
                module_id, sign_id = step
                seen = state["intros"]
                show_intro = module_id and module_id not in seen
                self.store.save_conversation(
                    channel,
                    sender_id,
                    pending=sign_id,
                    intros=seen | ({module_id} if show_intro else set()),
                )
                asked = self._ask(sign_id, module_id if show_intro else None)
                # The same instruction twice in a row ("Offer your child some water." before
                # "refuses it?" and again before "drinks eagerly?") is said once in a check.
                said = {
                    m["text"] for m in getattr(self.store, "messages", lambda _a: [])(aid) if m["direction"] == "out"
                }
                return [r for r in asked if not (r.kind == "instruction" and r.text in said)]

        result = self.engine.classify(facts, sources)
        if result.colour != "pink":
            # Home care or seen today: the vaccine questions come just before the result.
            # An emergency result is never held back.
            pre = self._before_result(channel, sender_id, aid, facts)
            if pre:
                return pre
        before = self.store.outcome_before(aid) if hasattr(self.store, "outcome_before") else None
        self.store.complete_assessment(aid, result, self.engine.version)
        if result.colour == "pink":
            self._alert("emergency", "Emergency result", channel, sender_id, state, level="bad", key=f"emergency:{aid}")
        self.store.save_conversation(channel, sender_id, stage="done", pending=None)
        self.store.audit(
            "completed_assessment",
            channel=channel,
            sender_id=sender_id,
            child_id=state["child_id"],
            detail=f"{aid} {result.colour}",
        )
        data = format_result(result, self.engine, facts)
        if not_covered(self.engine, facts, result):
            # Nothing the guideline checks was present, so "care at home"
            # would claim more than the assessment showed.
            block = self.engine.rules["not_covered"]
            action = block["action"]
            # A problem it cannot assess was named, and the parent was told to come in today:
            # the result says so too, not "if you are worried".
            named = self._other_problem(self.store.parent_words(state["assessment_id"]))
            if named and block.get("action_named"):
                action = block["action_named"].format(quote=named)
            data.update(header=block["header"], action=action, not_covered=True)
        child = self.store.get_child(state["child_id"]) if state.get("child_id") else None
        data = personal_result(data, result, self.engine, facts, child.label if child else None)
        replies = []
        if before and before != result.colour:
            # This assessment had an outcome before the family corrected an
            # answer. The one change worth a word to the family: a correction
            # must never quietly talk them out of going to emergency. Anything
            # else, the new result says for itself.
            if before == "pink":
                replies.append(
                    Reply(
                        "note",
                        "Updated recommendation, based on your change. "
                        "If you are still worried, take your child to Shalamar "
                        "emergency anyway.",
                    )
                )
            self.store.audit(
                "outcome_changed",
                channel=channel,
                sender_id=sender_id,
                child_id=state.get("child_id") or "",
                detail=f"{aid} {before}->{result.colour}",
            )
        scheduled = self._schedule_checkin(channel, sender_id, state, aid, result, data.get("not_covered", False))
        follow = data.get("follow_up")
        if scheduled and data.get("footer") and follow and follow.get("lines"):
            # One timing line: when Shalamar will check, and the 72 hours.
            follow["lines"][0] = f"{(scheduled.text or '').strip()} {follow['lines'][0]}"
            scheduled = None
        replies.append(Reply("result", data=data))
        if scheduled:
            replies.append(scheduled)
        if result.colour != "pink":
            replies += self._immunisation_advice(state["child_id"], facts)
            replies += self._supplements(state["child_id"], facts)
            replies += self._locked_note(sender_id, state.get("child_id"))
        return replies

    def _other_problem(self, text: str) -> str | None:
        """The parent's words for a problem the guideline does not cover, or None (the word list)."""
        block = self.engine.rules.get("out_of_scope") or {}
        limit = block.get("max_quote", 80)
        if not text.strip():
            return None
        return _out_of_scope_quote(text, block.get("words", []), limit)

    def _before_result(self, channel, sender_id, aid, facts) -> list[Reply]:
        """The vaccine questions, each asked once per check, before a home-care or
        seen-today result. They never change the result."""
        state = self._conversation(channel, sender_id)
        asked = state["retried"]
        child_id = state["child_id"]
        if "immunisation_up_to_date" not in facts and "pre:immunisation" not in asked:
            self.store.save_conversation(channel, sender_id, retried=asked | {"pre:immunisation"})
            q = self._immunisation_question(child_id, aid, facts, "green")
            if q:
                self.store.save_conversation(channel, sender_id, stage="immunisation", pending=None)
                return [q]
        return []

    def _immunisation_advice(self, child_id, facts) -> list[Reply]:
        """What the vaccine answer means, given with the result rather than before it."""
        block = self.engine.rules.get("immunisation")
        answer = facts.get("immunisation_up_to_date", "missing")
        if not block or answer not in (True, False):
            return []
        if answer is False:
            child = self.store.get_child(child_id)
            return [Reply("advice", block["behind"].format(name=child.label if child else "your child"))]
        through = facts.get("immunisation_through") or 0
        later = [d for d in block["schedule"] if d["age_months"] > through]
        return [Reply("advice", block["up_to_date"].format(next=later[0]["when"]) if later else block["complete"])]

    def _supplements(self, child_id, facts) -> list[Reply]:
        """IMNCI p.11: vitamin A every 6 months from 6 months, deworming every
        6 months from 1 year. A reminder, not a question."""
        block = self.engine.rules.get("supplements")
        age = facts.get("age_months")
        if not block or age is None or age < block["vitamin_a_from_months"]:
            return []
        child = self.store.get_child(child_id) if child_id else None
        name = child.label if child else "your child"
        key = "both" if age >= block["deworming_from_months"] else "vitamin_a"
        return [Reply("advice", block[key].format(name=name))]

    # ------------------------------------------------------------------
    # Check-ins (src/shalamar/checkins.py) - checking back on a child sent home
    # ------------------------------------------------------------------
    def _schedule_checkin(self, channel, sender_id, state, aid, result, not_covered) -> Reply | None:
        child_id = state.get("child_id")
        if not child_id or not hasattr(self.store, "add_checkin"):
            return None
        planned = None if not_covered else chk.plan(self.engine, result)
        if planned is None:
            # Emergency (or nothing to check on): anything still waiting is withdrawn.
            self.store.db.execute(
                """UPDATE checkin SET status='cancelled', note='newer outcome needs no check-in'
                                     WHERE child_id=? AND status='scheduled'""",
                (child_id,),
            )
            self.store.db.commit()
            return None
        days, questions = planned
        due = datetime.now(UTC) + timedelta(days=days)
        self.store.add_checkin(aid, channel, sender_id, child_id, due.isoformat(timespec="seconds"), questions)
        child = self.store.get_child(child_id)
        text = self.engine.rules["checkins"]["scheduled"].format(
            name=child.label if child else "your child", days=chk.days_text(days)
        )
        return Reply("note", text)

    def _close_unfinished(self, channel: str, sender_id: str, checkin: dict) -> None:
        """A check-in starting over a check the family left half-way: that check is closed as
        abandoned, as when they choose to start again, rather than left "in progress" for good.
        (A check still under way never gets here: checkins.run_due waits for it.)"""
        state = self.store.get_conversation(channel, sender_id) or {}
        aid = state.get("assessment_id")
        if (
            aid
            and aid != checkin["assessment_id"]
            and state.get("stage") not in (None, "done", "checkin", "checkin_wait")
        ):
            self.store.abandon_assessment(aid)

    def await_checkin(self, checkin: dict) -> None:
        """A template went out: the family's next message starts the questions."""
        self._close_unfinished(checkin["channel"], checkin["sender_id"], checkin)
        self.store.save_conversation(
            checkin["channel"],
            checkin["sender_id"],
            stage="checkin_wait",
            pending=f"checkin:{checkin['id']}:0",
            child_id=checkin["child_id"],
            assessment_id=checkin["assessment_id"],
            pending_change=None,
        )
        self.store.update_checkin(
            checkin["id"],
            status="sent",
            sent_at=datetime.now(UTC).isoformat(timespec="seconds"),
            note="sent as a WhatsApp template",
        )

    def start_checkin(self, checkin: dict) -> list[Reply]:
        """The opening line and first question, when a check-in falls due."""
        ch, sender = checkin["channel"], checkin["sender_id"]
        self.store.update_checkin(checkin["id"], status="sent", sent_at=datetime.now(UTC).isoformat(timespec="seconds"))
        child = self.store.get_child(checkin["child_id"])
        name = child.label if child else "your child"
        self._close_unfinished(ch, sender, checkin)
        self.store.save_conversation(
            ch,
            sender,
            stage="checkin",
            pending=f"checkin:{checkin['id']}:0",
            child_id=checkin["child_id"],
            assessment_id=checkin["assessment_id"],
            pending_change=None,
        )
        replies = [
            Reply("note", self.engine.rules["checkins"]["opening"].format(name=name)),
            *self._checkin_question(checkin, name),
        ]
        self.store.audit(
            "checkin_sent", channel=ch, sender_id=sender, child_id=checkin["child_id"], detail=checkin["assessment_id"]
        )
        self._log(ch, sender, None, replies)
        return replies

    def _checkin_questions(self, channel, sender_id, state) -> list[Reply]:
        """After a template: whatever they replied, the questions begin."""
        checkin = self.store.get_checkin(_checkin_id(state["pending"]))
        if checkin is None:
            self.store.save_conversation(channel, sender_id, stage="done", pending=None)
            return self._begin(channel, sender_id)
        self.store.save_conversation(channel, sender_id, stage="checkin")
        child = self.store.get_child(checkin["child_id"])
        return self._checkin_question(checkin, child.label if child else "your child")

    def _checkin_aid(self, checkin: dict) -> str | None:
        """The picture or clip for the check-in question waiting: its sign's, if it has one."""
        q = checkin["questions"][len(checkin["answers"])]
        spec = self.engine.signs.get(q.get("sign", ""))
        return _picture(spec) if spec else None

    def _checkin_question(self, checkin: dict, name: str) -> list[Reply]:
        """The next question, with its picture or clip offered on a button, as in the check."""
        q = checkin["questions"][len(checkin["answers"])]
        replies = []
        aid = self._checkin_aid(checkin)
        if aid:
            block = self.engine.rules["picture"]
            video = aid.lower().endswith(".mp4")
            replies.append(
                Reply(
                    "offer",
                    block["video_offer" if video else "offer"],
                    {"options": [{"id": "show picture", "label": block["video_option" if video else "option"]}]},
                )
            )
        replies.append(Reply("question", q["text"].format(name=name), {"options": list(BOOL_OPTIONS)}))
        return replies

    def _checkin_answer(self, channel, sender_id, state, text) -> list[Reply]:
        checkin = self.store.get_checkin(_checkin_id(state.get("pending")))
        if checkin is None:
            self.store.save_conversation(channel, sender_id, stage="done", pending=None)
            return self._finished(channel, sender_id, state, text)
        child = self.store.get_child(checkin["child_id"])
        name = child.label if child else "your child"
        if _tidy(text) in _PICTURE_WORDS and self._checkin_aid(checkin):
            return [Reply("picture", data={"image": self._checkin_aid(checkin)})]
        questions, answers = checkin["questions"], dict(checkin["answers"])
        asked = questions[len(answers)]
        spec = self.engine.signs.get(asked.get("sign", ""), {})
        if spec.get("strict_answer") and not parse_answer(spec, text)[1]:
            # A danger sign takes only a clear answer here too, as in the check: "no he had a
            # seizure" is asked again, and unclear twice counts as not sure (an emergency).
            unclear = f"unclear:checkin:{asked['key']}"
            if unclear in state["retried"]:
                self.store.audit(
                    "unclear_danger_sign", channel=channel, sender_id=sender_id, detail=f"checkin {asked['key']}"
                )
                answer = None
            else:
                self.store.save_conversation(channel, sender_id, retried=state["retried"] | {unclear})
                return [
                    Reply("note", "Sorry, I did not follow. Please tap an option: Yes, No or Not sure."),
                    *self._checkin_question(checkin, name)[-1:],
                ]
        else:
            answer = _yes_no(text)
        if answer is _NEITHER:
            return [Reply("note", "Sorry - yes, no, or not sure?"), *self._checkin_question(checkin, name)[-1:]]
        answers[questions[len(answers)]["key"]] = answer
        # A question with `skip_if` is not asked when that earlier answer was yes: counted as fine.
        while len(answers) < len(questions) and answers.get(questions[len(answers)].get("skip_if", "")) is True:
            nxt = questions[len(answers)]
            answers[nxt["key"]] = nxt["improved_if"] == "yes"
        level = chk.score(questions, answers)
        self.store.update_checkin(checkin["id"], answers=answers)
        if level != "pink" and len(answers) < len(questions):
            checkin["answers"] = answers
            # Each question has its own name in `pending`, so its buttons carry their own token
            # (state_token): a second tap on the last question's "No" is not taken as the answer
            # to this one.
            self.store.save_conversation(channel, sender_id, pending=f"checkin:{checkin['id']}:{len(answers)}")
            return self._checkin_question(checkin, name)

        # Finished - or a sign that means emergency now, which ends it at once.
        block = self.engine.rules["checkins"]
        self.store.update_checkin(
            checkin["id"],
            status="answered",
            outcome=level,
            answered_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        self.store.save_conversation(channel, sender_id, stage="done", pending=None)
        if level != "green":
            self._alert(
                "checkin",
                "Check-in: not improving" + (", emergency now" if level == "pink" else ""),
                channel,
                sender_id,
                None,
                level="bad" if level == "pink" else "warn",
                child_id=checkin["child_id"],
                assessment_id=checkin["assessment_id"],
                key=f"checkin:{checkin['id']}",
            )
        self.store.audit(
            "checkin_answered",
            channel=channel,
            sender_id=sender_id,
            child_id=checkin["child_id"],
            detail=f"{checkin['assessment_id']} {level}",
        )
        if level == "green":
            text_out = block["improved"].format(name=name)
            mine = {q["key"] for q in questions}
            for entry in block["by_classification"].values():
                if entry.get("improved_text") and any(q["key"] in mine for q in entry.get("questions", [])):
                    text_out += "\n\n" + entry["improved_text"].format(name=name)
            return [Reply("advice", f"{text_out}\n\n{self._liability()}")]
        tier = self.engine.tiers[level]
        return [
            Reply(
                "result",
                data={
                    "colour": level,
                    # The same headline as a check's result, with the child's name: it has
                    # agreed Urdu, so an Urdu family does not get an English heading.
                    "header": self.engine.rules["result"]["headline"][level].format(name=name),
                    "emoji": self.engine.rules["result"].get("emoji", {}).get(level, ""),
                    "location": dict(self.engine.rules["result"].get("location") or {}) or None,
                    "action": f"{block['not_improved'][level].format(name=name)}\n\n{self._liability()}",
                    "reasons": [],
                    "notes": [],
                    "escalated": False,
                    "advice": None,
                    "follow_up": None,
                    "checkin": True,
                    "tier": tier.get("id"),
                },
            ),
        ]

    # ------------------------------------------------------------------
    # Immunisation - advice after the outcome, never part of it
    # ------------------------------------------------------------------
    def _immunisation_question(self, child_id, aid, facts, colour) -> Reply | None:
        """Ask whether the vaccines due by this age have been given.

        Not after an emergency outcome, and not again for a child already
        confirmed up to date for the doses due at this age.
        """
        block = self.engine.rules.get("immunisation")
        if not block or colour == "pink":
            return None
        due = _vaccines_due(block, facts.get("age_months"))
        if not due:
            return None
        through = due[-1]["age_months"]
        for past in self.store.history(child_id):
            if (
                past.facts.get("immunisation_up_to_date") is True
                and (past.facts.get("immunisation_through") or -1) >= through
            ):
                return None
        child = self.store.get_child(child_id)
        return Reply(
            "question",
            block["question"].format(name=child.label if child else "your child", due=_join([d["when"] for d in due])),
            {"options": list(BOOL_OPTIONS)},
        )

    def _immunisation_answer(self, channel, sender_id, state, text) -> list[Reply]:
        # Asked just before the result: whatever the reply, the result comes next (what the
        # answer means is said with the result). Never holds the result back.
        answer = _yes_no(text)
        aid = state["assessment_id"]
        if answer is not _NEITHER:
            block = self.engine.rules["immunisation"]
            due = _vaccines_due(block, self._facts(aid).get("age_months"))
            self.store.record_fact(aid, "immunisation_up_to_date", answer, "asked_parent")
            self.store.record_fact(aid, "immunisation_through", due[-1]["age_months"], "asked_parent")
            self.store.audit(
                "immunisation",
                channel=channel,
                sender_id=sender_id,
                child_id=state.get("child_id"),
                detail=f"{aid} {answer}",
            )
        self.store.save_conversation(channel, sender_id, stage="asking", pending=None)
        return self._next(channel, sender_id)

    def _ask(self, sign_id: str, module_id: str | None) -> list[Reply]:
        """`module_id` is passed only the first time a section is entered,
        so the section heading appears once rather than before every question."""
        replies = []
        if module_id:
            module = next((m for m in self.engine.modules if m["id"] == module_id), None)
            if module and module.get("intro"):
                replies.append(Reply("section", urdu.intro(module_id, module["intro"], _LANGUAGE.get())))
        spec = self.engine.signs[sign_id]
        block = self.engine.rules["picture"]
        if spec.get("instruction"):
            english = " ".join(spec["instruction"].split())
            said: dict[str, Any] = {}
            _aloud(said, f"{sign_id}.instruction")
            replies.append(Reply("instruction", urdu.sign(sign_id, "instruction", english, _LANGUAGE.get()), said))
        # With a clip, the picture always shown with the question gives way to it.
        question = self._question(sign_id, image=None if spec.get("video") else spec.get("image"))
        # A picture or clip offered rather than shown: a near-empty message with one button, sent
        # just under the question (whatsapp.as_messages), so an offer does not come before every
        # question. It rides on the question, which stays the last reply.
        if spec.get("video"):
            question.data["offer"] = {
                "text": block["video_offer"],
                "options": [{"id": "show picture", "label": block["video_option"]}],
            }
        elif spec.get("picture") and not spec.get("image"):
            question.data["offer"] = {
                "text": block["offer"],
                "options": [{"id": "show picture", "label": block["option"]}],
            }
        replies.append(question)
        return replies

    def _question(self, sign_id: str, image: str | None = None) -> Reply:
        spec = self.engine.signs[sign_id]
        data: dict[str, Any] = {"options": _bool_options(spec)} if spec["type"] == "bool" else {}
        # A visual aid, where the rulebook names one for this sign. Shown with
        # the question rather than instead of it - the words still have to
        # stand on their own for anyone who cannot load the picture.
        if image:
            data["image"] = image
        # The same question read aloud, for a family who asked for that. It rides beside the
        # picture rather than replacing it, and a missing recording costs nothing.
        _aloud(data, sign_id)
        text = urdu.sign(sign_id, "question", question_text(self.engine, sign_id), _LANGUAGE.get())
        return Reply("question", text, data)

    def _danger_signs(self) -> set:
        """Every question the general danger signs rest on, the "last 6 hours" one included."""
        return set(collect_signs(self.engine.derived.get("any_danger_sign", {}), self.engine))
