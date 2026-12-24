"""What comes after an answer: the next question the rules still need, or the result."""

from __future__ import annotations

from typing import Any

from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import result
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.questions import needed_questions
from shalamar_paediatrics.store import Place, in_check


def next_step(turn: Turn) -> list[Reply]:
    """The next question, or the result once nothing more is needed."""
    state = turn.in_place()
    _, check = in_check(state)
    facts, sources = turn.store.facts(check), turn.store.sources(check)
    if not settled(turn.engine, facts, sources) and (step := next(needed_questions(turn.engine, facts), None)):
        return next_question(turn, state, *step)
    return result.finish(turn, state, facts, sources)


def settled(engine: Engine, facts: dict[str, Any], sources: dict[str, Any]) -> bool:
    """Whether the outcome is already an emergency for certain, so nothing more is asked. Certainty on
    one finding settles it: unrelated unknowns no longer matter (a 6-week-old, out of scope, is not
    asked about ears first). "Not sure" on a sign that would make this an emergency is one too, and is
    told at once rather than after the remaining questions."""
    findings = engine.classify(facts, sources).findings
    return any(f.colour == "pink" and f.certain for f in findings) or engine.unsure_emergency(facts)


def next_question(turn: Turn, state: Place, module: str | None, sign: str) -> list[Reply]:
    """This question, under its section's heading the first time that section is reached."""
    _, check = in_check(state)
    heading = module if module and module not in state["intros"] else None
    turn.move(pending=sign, intros=state["intros"] | ({heading} if heading else set()))
    asked = prompts.ask(turn.engine, sign, heading)
    # The same instruction twice in a row ("Offer your child some water." before "refuses it?" and
    # again before "drinks eagerly?") is said once in a check.
    said = {m["text"] for m in turn.store.messages(check) if m["direction"] == "out"}
    return [r for r in asked if not (r.kind == "instruction" and r.text in said)]
