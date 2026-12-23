"""The paediatric chatbot as the platform sees it: a `router.Bot` like any plugged-in chatbot, with its
optional hooks (src/shalamar/router.py, src/shalamar/signup.py). Its answers are the conversation's
(src/shalamar/conversation.py), made into plug items in its own layout (src/shalamar/paediatric_items.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from shalamar import checkins, medicine, paediatric_items
from shalamar.conversation import Conversation
from shalamar.items import Item
from shalamar.paediatric_description import PROGRAMME
from shalamar.replies import Reply

# A family that stops answering part-way through a check (the same rule as "Needs attention"):
# no message for this long, within the last day.
QUIET_AFTER = timedelta(minutes=30)
QUIET_WITHIN = timedelta(hours=24)


class PaediatricBot:
    """The children's conversation on one channel (WhatsApp)."""

    def __init__(self, conv: Conversation, channel: str) -> None:
        self.conv, self.channel = conv, channel

    # ---- router.Bot --------------------------------------------------------------------------
    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> list[Item]:
        return self.reply_items(self.conv.receive(self.channel, patient, text or ""))

    def unreadable(self, patient: str, what: str) -> list[Item]:
        """A message it cannot open (a voice note): `what` it was, "sent a voice note"."""
        return self.reply_items(self.conv.receive(self.channel, patient, None, what))

    def open(self, patient: str) -> list[Item]:
        """Picked from the menu: the question that was waiting, or a new check."""
        return self.reply_items(self.conv.carry_on(self.channel, patient))

    def finished(self, patient: str) -> bool:
        state = self.conv.store.get_conversation(self.channel, patient)
        return state is not None and state["stage"] == "done"

    def tap_state(self, patient: str) -> str:
        return self.conv.tap_state(self.channel, patient)

    def stale_tap(self, patient: str) -> list[Item]:
        return self.reply_items(self.conv.stale_tap(self.channel, patient))

    def awaits_reply(self, patient: str) -> bool:
        """A check-in or medicine reminder it sent, or staff have stopped it for the family or paused
        it for everyone (it answers those itself)."""
        return self.conv.awaits_reply(self.channel, patient)

    def follows_outcome(self, patient: str, text: str) -> bool:
        """ "Thanks" after a result, or "I can't get there" after an emergency."""
        return self.conv.follows_outcome(self.channel, patient, text)

    def case_of(self, patient: str) -> str | None:
        """The check the family is on, for an alert about them."""
        state = self.conv.store.get_conversation(self.channel, patient) or {}
        return state.get("assessment_id")

    def due(self, now: datetime, outbox) -> list[str]:
        """Its scheduled round (src/shalamar/router.py, `Outbox`): check-ins and medicine reminders
        that have fallen due, and an alert for each family gone quiet part-way through a check.
        What was done, for the log."""

        def deliver(to: str, replies: list[Reply]) -> bool:
            # The family's own lock, so a message from them waits; False if any message did not go,
            # so it is not recorded as sent (every message is still tried).
            with outbox.lock(to):
                return outbox.send(to, self.reply_items(replies))

        done = checkins.run_due(
            self.conv.store, self.conv, self.channel, deliver, now=now, template=outbox.template, lock=outbox.lock
        )
        done += medicine.run_due(self.conv.store, self.conv, self.channel, deliver, now=now)
        return done + alert_quiet(self.conv, now)

    @staticmethod
    def reply_items(replies: list[Reply]) -> list[Item]:
        """Its `Reply` objects (its own and sign-up's, when sign-up is about it) in its layout."""
        return paediatric_items.items(replies)

    # ---- sign-up's hooks (src/shalamar/signup.py) --------------------------------------------
    unreadable_urgent = Conversation.unreadable_urgent

    def answer_first(self, channel: str, number: str, text: str) -> list[Reply] | None:
        return self.conv.answer_first(channel, number, text)

    def subject_label(self, child_id: str) -> str:
        return self.conv.subject_label(child_id)

    def code_accepted(self, channel: str, number: str, child_id: str) -> None:
        self.conv.code_accepted(channel, number, child_id)

    def after_language(self, channel: str, number: str, language: str) -> list[Reply]:
        return self.conv.after_language(channel, number, language)

    def begin(self, channel: str, number: str) -> list[Reply]:
        return self.conv.begin(channel, number)

    def codes_accepted(self, channel: str, number: str, child_ids: list[str], notes: list[Reply]) -> list[Reply]:
        return self.conv.codes_accepted(channel, number, child_ids, notes)

    def wrong_code(self, channel: str, number: str) -> list[Reply] | None:
        return self.conv.wrong_code(channel, number)


def alert_quiet(conv: Conversation, now: datetime) -> list[str]:
    """Alert staff when a family goes quiet part-way through a check (no message for 30 minutes,
    within the last day): once per check, not while paused for everyone or stopped for them."""
    if conv.paused_all():
        return []
    rows = conv.store.db.execute(
        """SELECT channel, sender_id, child_id, assessment_id FROM conversation
            WHERE stage IN ('opening', 'asking') AND assessment_id IS NOT NULL
              AND updated_at BETWEEN ? AND ?""",
        ((now - QUIET_WITHIN).isoformat(timespec="seconds"), (now - QUIET_AFTER).isoformat(timespec="seconds")),
    ).fetchall()
    done = []
    for r in rows:
        if conv.stopped(r["channel"], r["sender_id"]):
            continue
        new = conv.store.add_alert(
            "quiet",
            "A family went quiet part-way through a check",
            level="warn",
            detail=conv._who(r["sender_id"], r["child_id"]),
            assessment_id=r["assessment_id"],
            child_id=r["child_id"],
            sender_id=r["sender_id"],
            key=f"quiet:{r['assessment_id']}",
            programme=PROGRAMME,
        )
        if new:
            done.append(f"{r['assessment_id']} quiet")
    return done
