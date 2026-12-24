"""The family's children whose own code has not been accepted yet: never offered, never checked."""

from __future__ import annotations

import re

from shalamar.replies import Reply
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.store import Child, Place
from shalamar_paediatrics.wording.results import _join


def named(turn: Turn, state: Place, text: str) -> list[Reply] | None:
    """A message naming a child of the family whose code has not been accepted (its whole name,
    as a word; a name typed in another script or spelled otherwise is not recognised): the agreed
    line about them, then the question on screen again. The words are never an answer, so they
    are filed under no other child. None when no such child is named."""
    if not turn.require_enrolment or not text:
        return None
    waiting = [
        k for k in child_codes.locked(turn.store, turn.sender_id, but=state.get("child_id"))
        if re.search(rf"(?<!\w){re.escape(k.label.strip())}(?!\w)", text, re.IGNORECASE)
    ]  # fmt: skip
    if not waiting:
        return None
    told = how_to_unlock(turn, waiting)
    for k in waiting:
        turn.audit("locked_child_named", child_id=k.id)
    if state.get("stage") == "identify":
        return [told, prompts.who_prompt(usable(turn))]
    again = turn.last_question()
    return [told, Reply(again["kind"], again["text"], again["data"])] if again else [told]


def note(turn: Turn, child_id: str | None) -> list[Reply]:
    """At the end of a check: the family's other children who cannot be checked yet, and how
    to unlock them (their own code)."""
    if not turn.require_enrolment:
        return []
    waiting = child_codes.locked(turn.store, turn.sender_id, but=child_id)
    return [how_to_unlock(turn, waiting)] if waiting else []


def how_to_unlock(turn: Turn, waiting: list[Child]) -> Reply:
    """The agreed line about children whose codes are still to be sent."""
    block = turn.engine.rules["child_codes"]
    if len(waiting) == 1:
        return Reply("note", block["locked_one"].format(name=waiting[0].label))
    return Reply("note", block["locked_many"].format(names=_join([k.label for k in waiting])))


def usable(turn: Turn) -> list[Child]:
    """The children the family may check now: a child whose own code has not been accepted
    yet is not offered (bots/paediatrics/src/shalamar_paediatrics/child_codes.py). Without enrolment (development, where any
    number may use the chatbot) there are no codes, so every child is offered."""
    kids = turn.store.children(turn.household())
    if not turn.require_enrolment:
        return kids
    return child_codes.usable(turn.store, kids)
