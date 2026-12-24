""" "Go back": the last answer is taken off the check and its question asked again."""

from __future__ import annotations

import json

from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.store import Place


def go_back(turn: Turn, state: Place) -> list[Reply]:
    """Undo the family's last answer and ask that question again.

    Works mid-assessment and after the outcome. The answer is removed
    from the assessment, but the exchange stays in the conversation
    record and the change is audited, so a clinician can see it."""
    aid = state.get("assessment_id")
    if state.get("stage") in ("checkin", "checkin_wait"):
        # A check-in's answers are not the check's: going back here would take an answer off
        # the original check. Not offered in a check-in.
        return [Reply("note", "There is no earlier answer to go back to.")]
    last = turn.store.last_answer(aid) if aid else None
    updated = aid is not None and turn.store.questions_version(aid) != turn.engine.questions_version
    if aid is None or last is None or last["name"] not in turn.engine.signs or updated:
        return [Reply("note", "There is no earlier answer to go back to.")]
    if state.get("stage") in ("done", "immunisation"):
        turn.store.reopen_assessment(aid)
    turn.store.remove_fact(aid, last["name"])
    turn.move(stage="asking", pending=last["name"], retried=state.get("retried", set()) - {last["name"]})
    turn.audit(
        "answer_undone",
        child_id=state.get("child_id") or "",
        detail=f"{aid} {last['name']}={json.dumps(last['value'])}",
    )
    return [Reply("note", "No problem, let's redo that one."), *prompts.ask(turn.engine, last["name"], None)]
