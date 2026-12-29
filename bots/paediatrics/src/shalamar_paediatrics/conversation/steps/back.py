""" "Go back": the last answer is taken off the check and its question asked again."""

from __future__ import annotations

import json

from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.rules.logic import FROM_READING, NOT_MEASURED
from shalamar_paediatrics.store import Place
from shalamar_paediatrics.words import say


def go_back(turn: Turn, state: Place) -> list[Reply]:
    """Undo the family's last answer and ask that question again.

    Works mid-assessment and after the outcome. The answer is removed
    from the assessment, but the exchange stays in the conversation
    record and the change is audited, so a clinician can see it."""
    aid = state.get("assessment_id")
    if state.get("stage") in ("checkin", "checkin_wait"):
        # A check-in's answers are not the check's: going back here would take an answer off
        # the original check. Not offered in a check-in.
        return [Reply("note", say("back.nothing"))]
    last = turn.store.last_answer(aid) if aid else None
    updated = aid is not None and turn.store.questions_version(aid) != turn.engine.questions_version
    if aid is None or last is None or last["name"] not in turn.engine.signs or updated:
        return [Reply("note", say("back.nothing"))]
    if state.get("stage") in ("done", "immunisation"):
        turn.store.reopen_assessment(aid)
    # What a reading answered by itself goes with the reading.
    opened = turn.engine.signs[last["name"]].get("opens", {}).get("sign")
    if opened and turn.store.sources(aid).get(opened) == FROM_READING:
        turn.store.remove_fact(aid, opened)
    turn.store.remove_fact(aid, last["name"])
    turn.move(stage="asking", pending=last["name"], retried=state.get("retried", set()) - {last["name"]})
    turn.audit(
        "answer_undone",
        child_id=state.get("child_id") or "",
        detail=f"{aid} {last['name']}={json.dumps(NOT_MEASURED if last['source'] == NOT_MEASURED else last['value'])}",
    )
    return [Reply("note", say("back.redo")), *prompts.ask(turn.engine, last["name"], None)]
