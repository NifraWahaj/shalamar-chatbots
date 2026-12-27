"""Another child's code came in the middle of a check: finish it first, or change to that child."""

from __future__ import annotations

from shalamar.replies import Reply
from shalamar.typed import _tidy
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import identify, next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.commands import _FINISH_WORDS, _SWITCH_WORDS
from shalamar_paediatrics.store import Place, Stage
from shalamar_paediatrics.words import say


def offer(turn: Turn, child_ids: list[str]) -> Reply | None:
    """Children's codes accepted in the middle of another child's check: the family chooses, rather than
    losing the check under way (it used to jump). None when there is nothing to choose."""
    state = turn.place()
    if not state or state.get("stage") not in ("asking", "immunisation") or not (current := state.get("child_id")):
        return None
    kids = [k for k in (turn.store.get_child(c) for c in child_ids) if k is not None]
    new = next((k for k in kids if k.id != current), None)
    if new is None:
        return None
    names = {"new": new.label, "current": turn.name_now() or say("child.unnamed")}
    turn.move(stage="switch", paused_stage=state["stage"], pending_change={"switch_to": new.id})
    return finish_or_switch(turn, names)


def finish_or_switch(turn: Turn, names: dict[str, str]) -> Reply:
    block = turn.engine.rules["child_codes"]
    options = [{"id": "finish", "label": block["finish"]}, {"id": "switch", "label": block["switch"]}]
    return Reply("choice", block["mid_check"].format(**names), {"options": options})


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """Their answer to "finish the check under way first, or switch to the child whose code
    they just sent?"."""
    block = turn.engine.rules["child_codes"]
    new = turn.store.get_child((state.get("pending_change") or {}).get("switch_to", ""))
    names = {"new": new.label if new else say("child.other"), "current": turn.name_now() or say("child.unnamed")}
    choice = _tidy(text)
    if new is not None and choice in _SWITCH_WORDS:
        turn.audit("switched_child", child_id=new.id, detail=state.get("assessment_id") or "")
        return [Reply("note", block["switching"].format(**names)), *identify.opening_for(turn, new.id)]
    if new is None or choice in _FINISH_WORDS:
        back: Stage = state.get("paused_stage") or "asking"
        turn.move(stage=back, paused_stage=None, pending_change=None)
        note = Reply("note", block["finishing"].format(**names))
        pending = state.get("pending")
        if back == "asking" and pending:
            return [note, *prompts.ask(turn.engine, pending, None)]
        return [note, *next_question.next_step(turn)]
    return [finish_or_switch(turn, names)]
