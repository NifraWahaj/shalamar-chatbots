"""
The conversation, independent of how the parent is reaching us.

    conv = Conversation(Engine(), SQLiteStore())
    replies = conv.handle("whatsapp", "+923001234567", "my baby is coughing")

Nothing in this folder knows about HTTP, webhooks or terminals. A channel is a name and a sender id; a
message is text; the answer is a list of Reply. The web server is one adapter over this and WhatsApp is
another.

  - No session objects. State lives in the store, keyed by channel and sender. WhatsApp gives no session,
    and a reply may arrive the next morning, so anything held in memory would be gone by then.

  - The bot never assumes it is mid-sentence. Every message is handled from stored state, so a restart, a
    duplicate webhook or a six-hour gap all behave the same way.

This file is the way in, for the platform and the scheduled work. dispatch.py decides which step answers a
message; the steps are in steps/, one file each; what they share is turn.py, and the questions as the family
sees them are in prompts.py.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from shalamar import access as acc
from shalamar import signup, urdu, voice
from shalamar.replies import _LANGUAGE, _READ_ALOUD, Reply
from shalamar_paediatrics.conversation import dispatch
from shalamar_paediatrics.conversation.steps import (
    checkin,
    emergency,
    identify,
    resume,
    switch,
)
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import (
    _cannot_attend,
    _is_acknowledgement,
    _wants_restart,
)
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.questions import state_token
from shalamar_paediatrics.store import PaediatricStore, Place

# Said under the "I can only read written messages" line the first time only in a check, and in
# sign-up (src/shalamar/signup.py): this chatbot's own words.
UNSUPPORTED_URGENT = "If your child is very unwell, take them to Shalamar emergency now or call 1122."
# What a family is told when they send a photo, voice note or document (Conversation.unreadable).
UNSUPPORTED_ASK = (
    "I can only read written messages at the moment - I cannot open photos, "
    "voice notes or documents. Please type what is worrying you about your child."
)
UNREADABLE_MID_CHECK = signup.UNREADABLE_MID_CHECK


class Conversation:
    def __init__(self, engine: Engine, store: PaediatricStore, require_enrolment: bool = True) -> None:
        self.engine = engine
        self.store = store
        # Off only for testing. The pilot runs with it on.
        self.require_enrolment = require_enrolment

    def turn(self, channel: str, sender_id: str) -> Turn:
        """This family's turn, for the steps."""
        return Turn(self.engine, self.store, channel, sender_id, self.require_enrolment)

    # ---- a message -------------------------------------------------------------------------------
    def handle(self, channel: str, sender_id: str, text: str) -> list[Reply]:
        """Answer one message in the family's language (the questions and buttons in Urdu for a family who
        chose it, src/shalamar/urdu.py), and keep both sides of the exchange.

        What the family actually wrote, next to what was read from it and what they were told, is what
        lets a clinician check an outcome; the answers alone lose how the parent put things."""
        turn = self.turn(channel, sender_id)
        with speaking_to(turn):
            before = turn.place()
            replies = dispatch.answer(turn, text)
            turn.log(text, replies, before.get("pending") if before else None)
            return in_their_language(turn, replies)

    def receive(self, channel: str, sender_id: str, text: str | None, what: str = "") -> list[Reply]:
        """One message from a family, as the chatbot takes it in: `text` None is a message it cannot open
        (`what` it was: "sent a voice note").

        The very first message from a number is not greeted and then dropped: on WhatsApp the first message
        is already the parent's answer. Greeting them and discarding it would shift the whole conversation
        by one - the child ends up named after whatever they said next. The opening line only for a family
        that can use the chatbot (a number not registered, or still to send its code, never gets here), and
        once."""
        if text is None:
            return self.unreadable(channel, sender_id, what, UNSUPPORTED_ASK, urgent=UNSUPPORTED_URGENT)
        if self.store.get_conversation(channel, sender_id) is not None:
            return self.handle(channel, sender_id, text)
        intro = [r for r in self.greeting(channel, sender_id) if r.kind == "note"]
        rest = self.handle(channel, sender_id, text)
        # A code sent as the first message is answered with the greeting again; the opening line
        # once is enough.
        return intro + [r for r in rest if not (r.kind == "note" and any(r.text == i.text for i in intro))]

    def unreadable(self, channel: str, sender_id: str, what: str, reply: str, urgent: str = "") -> list[Reply]:
        """A voice note, photo or anything else the chatbot cannot open. It is kept in the conversation as
        "(sent a voice note)", so staff can see it arrived. The family gets `reply` (please type), and
        `urgent` (the emergency / 1122 line) under it the first time only in a check: a parent who sends
        three voice notes is told once, not three times."""
        turn = self.turn(channel, sender_id)
        note = f"({what})"
        if turn.unregistered():
            # An unregistered number gets the same "please register" reply as for a written
            # message, without the 1122 line.
            return self.handle(channel, sender_id, note)
        before = turn.place()
        told = before is not None and "unreadable_urgent" in before["intros"]
        urgent = "" if told else urgent
        if urgent and before is not None:  # no check yet: say it every time, and start nothing
            turn.move(intros=before["intros"] | {"unreadable_urgent"})
        replies = [Reply("note", "\n\n".join(filter(None, [reply, urgent])))]
        again = turn.last_question() if before is not None and before.get("stage") not in (None, "done") else None
        if again:
            # In the middle of a check: the question that was waiting is sent again under the note, so
            # the parent need not scroll up for it (found on a phone test). The 1122 line comes first,
            # so "please answer this question" sits just over the question.
            replies = [
                Reply("note", "\n\n".join(filter(None, [urgent, UNREADABLE_MID_CHECK]))),
                Reply(again["kind"], again["text"], again["data"]),
            ]
        turn.log(note, replies, before.get("pending") if before else None, typed=False)
        return replies

    def tap_state(self, channel: str, sender_id: str) -> str:
        """The state this family's question is in, put on every button sent (items.py), so a tap on an
        earlier question's button is told apart (`stale_tap`)."""
        return state_token(self.store.get_conversation(channel, sender_id))

    def stale_tap(self, channel: str, sender_id: str) -> list[Reply]:
        """A button tapped on a question this family answered long ago (see `state_token`).

        Treated like a message the chatbot cannot read: kept on the record so staff can see the parent did
        answer something, and answered with a line telling them which question is live. The question itself
        is not sent again - it is the message directly above, and repeating it would push it further up the
        screen."""
        turn = self.turn(channel, sender_id)
        block = self.engine.rules.get("buttons", {})
        before = turn.place()
        # The check has finished (or there is none): there is no "last question" to answer.
        waiting = before is not None and before.get("stage") != "done"
        note = block.get("stale" if waiting else "stale_done") or block.get("stale", "")
        if not note:
            return []
        replies = [Reply("note", note)]
        pending = before.get("pending") if before else None
        turn.log("(tapped an answer to an earlier question)", replies, pending, typed=False)
        return replies

    def greeting(self, channel: str, sender_id: str) -> list[Reply]:
        """Opening lines plus whatever the first question turns out to be.

        A number that has not sent its code (or agreed) yet is not greeted: its first message is the code,
        and the reply to that says the rest."""
        turn = self.turn(channel, sender_id)
        signed_up = acc.state_of(self.store.enrolment(sender_id)) == acc.ACTIVE and turn.agreed()
        if self.require_enrolment and not signed_up:
            return []
        replies = identify.opening_lines(turn)
        turn.log(None, replies)
        return replies

    # ---- for the platform's menu (src/shalamar/router.py), when there is more than one chatbot ----
    def carry_on(self, channel: str, sender_id: str) -> list[Reply]:
        """Picked from the menu: the question that was waiting is asked again, or a check starts."""
        turn = self.turn(channel, sender_id)
        with speaking_to(turn):
            state = turn.place()
            # The question on screen, with its instruction (or a new check); for the steps before
            # the questions, the last thing asked.
            replies = resume.carry_on(turn, state)
            again = turn.last_question() if not replies else None
            if again:
                replies = [Reply(again["kind"], again["text"], again["data"])]
            pending = state.get("pending") if state else None
            turn.log("(chose Paediatrics from the menu)", replies, pending, typed=False)
            return in_their_language(turn, replies)

    def awaits_reply(self, channel: str, sender_id: str) -> bool:
        """Whether this chatbot is waiting on this family whatever the menu says: a check-in it sent."""
        state = self.store.get_conversation(channel, sender_id)
        return bool(state and state["stage"] in ("checkin", "checkin_wait"))

    def follows_outcome(self, channel: str, sender_id: str, text: str) -> bool:
        """Whether a message after this chatbot's outcome still belongs to it: "thanks", or "I can't get
        there" after an emergency. Anything else after an outcome goes to the menu."""
        state = self.store.get_conversation(channel, sender_id)
        if not state or state["stage"] != "done":
            return False
        if _is_acknowledgement(text):
            return True
        check = state.get("assessment_id")
        return bool(check and self.store.outcome_before(check) == "pink" and _cannot_attend(text))

    def starts_again(self, channel: str, sender_id: str, text: str) -> bool:
        """Whether this message would start a check over: asking to, or still to say whether to carry on
        with one left hours ago. Not before an update, when families may only finish."""
        state: Place = self.store.get_conversation(channel, sender_id) or {}
        return state.get("stage") == "resuming" or _wants_restart(text)

    def stopped(self, channel: str, sender_id: str) -> dict[str, Any] | None:
        """Whether staff have stopped the assistant for this family."""
        return self.turn(channel, sender_id).stopped()

    def case_now(self, channel: str, sender_id: str) -> str | None:
        """The check this family is on now, if any: their messages are kept under it."""
        return self.turn(channel, sender_id).case_now()

    # ---- sign-up is the platform's (src/shalamar/signup.py): its hooks into this chatbot ----------
    # Said above a sign-up question when the family sends what cannot be read (a voice note).
    unreadable_urgent = UNSUPPORTED_URGENT

    def answer_first(self, channel: str, sender_id: str, text: str) -> list[Reply] | None:
        """What cannot wait for the language or the consent, once the number is in: an emergency typed
        in the chat. None: nothing to answer."""
        return emergency.typed(self.turn(channel, sender_id), (text or "").strip())

    def subject_label(self, child_id: str) -> str:
        """A child, as the family named them: for "Codes accepted: Sara and Ali."."""
        child = self.store.get_child(child_id)
        return child.label if child else child_id

    def code_accepted(self, channel: str, sender_id: str, child_id: str) -> None:
        self.turn(channel, sender_id).audit("child_code_accepted", child_id=child_id)

    def after_language(self, channel: str, sender_id: str, language: str) -> list[Reply]:
        """Voice notes are on from here for a language with recordings: said once, itself read aloud."""
        if not self.turn(channel, sender_id).reads_aloud():
            return []
        said: dict[str, Any] = {}
        if sound := voice.recording("voice.on", language):
            said["audio"] = sound
        return [Reply("note", self.engine.rules["read_aloud"]["on_by_default"], said)]

    def begin(self, channel: str, sender_id: str) -> list[Reply]:
        """Signed up (its consent agreed): the check begins."""
        return identify.begin(self.turn(channel, sender_id))

    def codes_accepted(self, channel: str, sender_id: str, child_ids: list[str], notes: list[Reply]) -> list[Reply]:
        """Children's codes accepted for a signed-up family, `notes` already said about them.
        Sent mid-check, the family is asked whether to finish the check under way or switch."""
        turn = self.turn(channel, sender_id)
        if (choice := switch.offer(turn, child_ids)) is not None:
            others = [r for r in notes if not (r.text or "").startswith(("Code accepted", "Codes accepted"))]
            return [*others, choice]
        known = [c for c in child_ids if self.store.get_child(c) is not None]
        if len(known) == 1:
            return notes + identify.opening_for(turn, known[0])
        return notes + identify.opening_lines(turn)

    def wrong_code(self, channel: str, sender_id: str) -> list[Reply] | None:
        """A code that is no one's, sent by a signed-up family. In the middle of a check a code is not an
        answer (found on a phone test: two codes at the harm question were read as "unclear twice", so an
        emergency). None: the message is read as usual."""
        turn = self.turn(channel, sender_id)
        state = turn.place()
        if state and state.get("stage") in ("asking", "harm_check", "opening"):
            return [Reply("note", acc.WRONG_CODE), *resume.carry_on(turn, state)]
        return None

    # ---- check-ins (follow_up/checkins.py) --------------------------------------------------------
    def await_checkin(self, due: dict[str, Any]) -> None:
        """A template went out: the family's next message starts the questions."""
        checkin.wait(self.turn(due["channel"], due["sender_id"]), due)

    def start_checkin(self, due: dict[str, Any]) -> list[Reply]:
        """The opening line and first question, when a check-in falls due."""
        return checkin.start(self.turn(due["channel"], due["sender_id"]), due)


@contextmanager
def speaking_to(turn: Turn) -> Iterator[None]:
    """The family's language and voice notes, for everything written while answering them."""
    language = _LANGUAGE.set(turn.language())
    aloud = _READ_ALOUD.set(turn.reads_aloud())
    try:
        yield
    finally:
        _LANGUAGE.reset(language)
        _READ_ALOUD.reset(aloud)


def in_their_language(turn: Turn, replies: list[Reply]) -> list[Reply]:
    return urdu.for_family(turn.store, turn.sender_id, replies)
