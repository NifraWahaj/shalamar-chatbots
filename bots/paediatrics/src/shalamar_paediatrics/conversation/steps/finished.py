"""A message after the result: thanks, an emergency family that cannot get there, or a new check."""

from __future__ import annotations

from shalamar.replies import Reply
from shalamar_paediatrics.conversation.steps import identify
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.commands import _cannot_attend, _is_acknowledgement
from shalamar_paediatrics.store import Place
from shalamar_paediatrics.words import say


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """A message once the assessment is over."""
    # Sent to emergency and saying they cannot get there: one line (call 1122) and staff
    # alerted to phone them. Never a fresh assessment, and no care advice.
    aid = state.get("assessment_id")
    outcome = turn.store.outcome_before(aid) if aid else None
    if aid and outcome == "pink" and _cannot_attend(text):
        return cannot_attend(turn, state, aid)
    # A message after a finished assessment starts a fresh one - unless
    # it is just an acknowledgement. "ok" is how a person closes a
    # conversation, not how they ask for another assessment.
    if _is_acknowledgement(text):
        name = turn.name_now() or say("child.unnamed")
        return [Reply("note", turn.engine.rules["conversation"]["closing"].format(name=name))]
    return identify.begin(turn)


def cannot_attend(turn: Turn, state: Place, aid: str) -> list[Reply]:
    """An emergency family that says it cannot get there: told to call 1122, staff alerted."""
    turn.alert(
        "cannot_attend",
        "Sent to emergency, family can't get there: phone them",
        state,
        level="bad",
        key=f"cannot_attend:{aid}",
    )
    turn.audit("cannot_attend", child_id=state.get("child_id"), detail=f"{aid} pink")
    return [Reply("note", turn.engine.rules["cannot_attend"]["pink"])]
