"""
The paediatric chatbot's storage: children, assessments, where each family's conversation is,
check-ins and the children's codes, in the platform's database file on the platform's
connection (src/shalamar/store/), so a message's changes save together.

Everything the assistant learns is written here. Two things drove the shape:

  1. Every assessment is kept in full, permanently. It is a clinical record.
     A fever three weeks ago is not "stale data" - repeated presentations are
     themselves a signal, and you can only see them if you kept them.

  2. Kept is not the same as still true. A stored fact may only be carried
     into a new assessment if the rules file marks it `carry_forward`. Age
     carries (recomputed from date of birth); today's fever does not.

Store is the interface the conversation needs; PaediatricStore is the implementation on SQLite.
"""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, TypedDict, Unpack

if TYPE_CHECKING:
    from shalamar.store import PlatformStore


class Part:
    """One part of the paediatric store: its tables, on the platform's connection (`db`); the
    platform's data through the platform's own methods (`platform`)."""

    platform: PlatformStore

    @property
    def db(self) -> sqlite3.Connection:
        raise NotImplementedError


Stage = Literal[
    "identify",  # which child it is about
    "opening",  # what is worrying them, in their own words
    "harm_check",  # swallowed something harmful, or hurt
    "asking",  # the questions
    "immunisation",
    "done",  # a result was given
    "resuming",  # carry on after a long gap, or start again
    "switch",  # another child's code came in the middle of a check
    "checkin_wait",  # a check-in's template went out
    "checkin",  # a check-in's questions
]


class Place(TypedDict, total=False):
    """Where a family is in the conversation, kept between their messages. `save_conversation` takes
    the parts that change; the rest stays as it was."""

    child_id: str | None
    assessment_id: str | None
    stage: Stage
    pending: str | None  # the question waiting for an answer, or "checkin:<id>:<question number>"
    retried: set[str]  # questions asked again after an unclear answer
    intros: set[str]  # introductions already given in this check
    paused_stage: Stage | None  # where to go back to, while "resuming" or "switch" waits
    pending_change: dict[str, Any] | None  # the child to change to, while "switch" waits
    updated_at: str  # set by the store at every save


def in_check(place: Place) -> tuple[str, str]:
    """The child and the check of a family in the middle of one."""
    child_id, assessment_id = place.get("child_id"), place.get("assessment_id")
    if not child_id or not assessment_id:
        raise LookupError("this family is not in a check")
    return child_id, assessment_id


@dataclass
class Child:
    id: str
    household_id: str
    label: str
    dob: str | None = None
    age_months_recorded: float | None = None
    age_recorded_at: str | None = None
    emr_id: str | None = None
    # "registered": entered by Shalamar staff (or, later, read from the EMR).
    # "parent": added during a conversation, so not on Shalamar's record.
    source: str = "parent"

    def age_months(self, at: datetime | None = None) -> float | None:
        """Current age, recomputed rather than remembered.

        A stored number would silently rot - a child recorded as 11 months
        crosses the 12-month breathing threshold without anyone editing the
        record. Date of birth is preferred; where only an age was given we
        add the months elapsed since it was recorded.
        """
        at = at or datetime.now(UTC)
        if self.dob:
            born = datetime.fromisoformat(self.dob).replace(tzinfo=UTC)
            return (at - born).days / 30.4375
        if self.age_months_recorded is not None and self.age_recorded_at:
            rec = datetime.fromisoformat(self.age_recorded_at)
            if rec.tzinfo is None:
                rec = rec.replace(tzinfo=UTC)
            return self.age_months_recorded + (at - rec).days / 30.4375
        return None


@dataclass
class Assessment:
    id: str
    child_id: str
    started_at: str
    completed_at: str | None = None
    colour: str | None = None
    action: str | None = None
    escalated: bool = False
    state: str = "active"
    facts: dict[str, Any] = field(default_factory=dict)


class Store(ABC):
    """What the conversation needs of its own tables (the platform's are reached through the platform
    store). Implement again for PostgreSQL."""

    @abstractmethod
    def children(self, household_id: str) -> list[Child]: ...
    @abstractmethod
    def add_child(
        self, household_id: str, label: str, *, dob: str | None = None, age_months: float | None = None
    ) -> Child: ...
    @abstractmethod
    def get_child(self, child_id: str) -> Child | None: ...
    @abstractmethod
    def start_assessment(self, child_id: str, questions_version: str | None = None) -> Assessment: ...
    @abstractmethod
    def questions_version(self, assessment_id: str) -> str | None: ...
    @abstractmethod
    def record_fact(self, assessment_id: str, name: str, value: Any, source: str, evidence: str = "") -> None: ...
    @abstractmethod
    def add_parent_words(self, assessment_id: str, text: str) -> None: ...
    @abstractmethod
    def sources(self, assessment_id: str) -> dict[str, Any]:
        """How each fact in this assessment was obtained."""

    @abstractmethod
    def complete_assessment(self, assessment_id: str, result: Any, rules_version: str | None = None) -> None: ...
    @abstractmethod
    def history(self, child_id: str, limit: int = 10) -> list[Assessment]: ...
    @abstractmethod
    def get_conversation(self, channel: str, sender_id: str) -> Place | None: ...
    @abstractmethod
    def save_conversation(self, channel: str, sender_id: str, **changes: Unpack[Place]) -> None: ...
    @abstractmethod
    def clear_conversation(self, channel: str, sender_id: str) -> None: ...
    @abstractmethod
    def abandon_assessment(self, assessment_id: str) -> None: ...
    @abstractmethod
    def audit(
        self,
        action: str,
        *,
        channel: str = "",
        sender_id: str = "",
        child_id: str = "",
        detail: str = "",
        actor: str = "",
    ) -> None: ...
