"""One turn of the conversation: the family it is with, and what every step needs to answer them.

A step (steps/) is given the turn, reads where the family is (`place`), changes it (`move`) and returns
the replies. Nothing is kept here between messages: it is all in the store.
"""

from __future__ import annotations

from typing import Any, Unpack

from shalamar import access as acc
from shalamar import chatlog, voice
from shalamar.plug import Exchange
from shalamar.replies import Reply
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import Child, PaediatricStore, Place


class Turn:
    """The family on this channel and number, with the rules and the store."""

    def __init__(
        self, engine: Engine, store: PaediatricStore, channel: str, sender_id: str, require_enrolment: bool = True
    ) -> None:
        self.engine, self.store = engine, store
        self.channel, self.sender_id = channel, sender_id
        self.require_enrolment = require_enrolment

    # ---- where the family is ---------------------------------------------------------------------
    def place(self) -> Place | None:
        """Where the family is, or None when nothing is under way."""
        return self.store.get_conversation(self.channel, self.sender_id)

    def in_place(self) -> Place:
        """Where the family is, once a conversation has started."""
        place = self.place()
        if place is None:
            raise LookupError(f"no conversation with {self.channel}:{self.sender_id[-4:]}")
        return place

    def move(self, **changes: Unpack[Place]) -> None:
        """Change where the family is; what is not given stays."""
        self.store.save_conversation(self.channel, self.sender_id, **changes)

    def clear(self) -> None:
        """Nothing is under way any more."""
        self.store.clear_conversation(self.channel, self.sender_id)

    def case_now(self) -> str | None:
        """The check this family is on now, if any: their messages are kept under it."""
        place = self.place()
        return place.get("assessment_id") if place else None

    def last_question(self) -> dict[str, Any] | None:
        """The last question the family was asked, as it was sent."""
        last: dict[str, Any] | None = self.store.last_question(self.channel, self.sender_id)
        return last

    # ---- who they are ----------------------------------------------------------------------------
    def household(self) -> str:
        home: str = self.store.household_for(self.channel, self.sender_id)
        return home

    def child(self, child_id: str) -> Child:
        """A child the conversation is already about: on record by this point."""
        child = self.store.get_child(child_id)
        if child is None:
            raise LookupError(f"child {child_id} is not on record")
        return child

    def name_now(self) -> str | None:
        """The child this conversation is about, if one has been picked yet."""
        place = self.place()
        child_id = place.get("child_id") if place else None
        child = self.store.get_child(child_id) if child_id else None
        return child.label if child else None

    def language(self) -> str | None:
        """The language the family chose, if it has."""
        chosen: str | None = self.store.family_language(self.sender_id)
        return chosen

    def reads_aloud(self) -> bool:
        """Whether this family gets the questions as voice notes (voice.reads_aloud)."""
        return voice.reads_aloud(self.store, self.sender_id)

    def unregistered(self) -> bool:
        """A number nobody has registered: what it writes is not kept (only that it wrote, and
        when), since it has not agreed to anything."""
        return self.require_enrolment and acc.state_of(self.store.enrolment(self.sender_id)) == acc.UNKNOWN

    def agreed(self) -> bool:
        """Whether the family has agreed to this chatbot's consent."""
        return bool(self.store.consent(self.sender_id, PROGRAMME) == "agreed")

    def before_consent(self) -> bool:
        """A registered number that has not agreed to this chatbot's consent yet."""
        if not self.require_enrolment:
            return False
        state = acc.state_of(self.store.enrolment(self.sender_id))
        return state not in (acc.UNKNOWN, acc.DISABLED) and not self.agreed()

    def stopped(self) -> dict[str, Any] | None:
        """Whether staff have stopped the assistant for this family."""
        held: dict[str, Any] | None = self.store.held(self.household(), PROGRAMME)
        return held

    # ---- what is written down ----------------------------------------------------------------------
    def audit(self, action: str, **fields: Any) -> None:
        """An entry in the Audit Log about this family."""
        self.store.audit(action, channel=self.channel, sender_id=self.sender_id, **fields)

    def who(self, child_id: str | None) -> str:
        """ "Ayesha (Mother, ...4567)", for an alert."""
        child = self.store.get_child(child_id) if child_id else None
        relation = self.store.relation_of(self.sender_id)
        digits = "".join(c for c in self.sender_id if c.isdigit())
        number = f"...{digits[-4:]}" if len(digits) >= 9 else ""
        tag = ", ".join(x for x in (relation, number) if x)
        return (child.label if child else "A family") + (f" ({tag})" if tag else "")

    def alert(
        self,
        kind: str,
        title: str,
        state: Place | None,
        *,
        level: str = "warn",
        key: str | None = None,
        assessment_id: str | None = None,
        child_id: str | None = None,
    ) -> None:
        """Raise an alert for staff about this family."""
        place: Place = state or {}
        child_id = child_id or place.get("child_id")
        self.store.add_alert(
            kind,
            title,
            level=level,
            detail=self.who(child_id),
            case_ref=assessment_id or place.get("assessment_id"),
            subject=child_id,
            sender_id=self.sender_id,
            key=key,
            programme=PROGRAMME,
        )

    def log(self, text: str | None, replies: list[Reply], pending: str | None = None, *, typed: bool = True) -> None:
        """An exchange for the platform's conversation log (src/shalamar/chatlog.py), under the check the
        family is on now, with the question that was waiting. `typed`: `text` is the family's own
        words. Kept at once, not with the answer: this chatbot reads the log back while it answers
        (the question to ask again, `last_question`)."""
        exchange = Exchange(
            text,
            tuple(replies),
            case=self.case_now(),
            typed=typed,
            fields={"pending": pending} if pending else {},
        )
        chatlog.keep(self.store, self.channel, self.sender_id, exchange, programme=PROGRAMME,
                     require_enrolment=self.require_enrolment)  # fmt: skip
