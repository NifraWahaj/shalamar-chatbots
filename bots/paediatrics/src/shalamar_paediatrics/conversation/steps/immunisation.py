"""The answer to the vaccine question, asked just before a home-care or seen-today result."""

from __future__ import annotations

from shalamar.replies import Reply
from shalamar_paediatrics.conversation.steps import next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import _NEITHER, _yes_no
from shalamar_paediatrics.store import Place, in_check
from shalamar_paediatrics.wording.results import _vaccines_due


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """Whatever the reply, the result comes next (what the answer means is said with the result)."""
    said = _yes_no(text)
    child_id, aid = in_check(state)
    if said is not _NEITHER:
        block = turn.engine.rules["immunisation"]
        due = _vaccines_due(block, turn.store.facts(aid).get("age_months"))
        turn.store.record_fact(aid, "immunisation_up_to_date", said, "asked_parent")
        turn.store.record_fact(aid, "immunisation_through", due[-1]["age_months"], "asked_parent")
        turn.audit("immunisation", child_id=child_id, detail=f"{aid} {said}")
    turn.move(stage="asking", pending=None)
    return next_question.next_step(turn)
