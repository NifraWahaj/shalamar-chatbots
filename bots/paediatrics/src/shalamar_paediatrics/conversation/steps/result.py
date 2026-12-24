"""The result: the check is closed with it, staff are alerted when it is an emergency, and the family is
told, with the check-in, the vaccine advice and the reminders that go with it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import locked
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.symptoms import other_problem
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.rules.engine import Result
from shalamar_paediatrics.store import Place, in_check
from shalamar_paediatrics.wording.results import format_result, not_covered, personal_result


def finish(turn: Turn, state: Place, facts: dict[str, Any], sources: dict[str, str]) -> list[Reply]:
    """Close the check with its outcome and tell the family."""
    child_id, check = in_check(state)
    outcome = turn.engine.classify(facts, sources)
    urgent = outcome.colour == "pink"
    # Home care or seen today: the vaccine questions come just before the result. An emergency is
    # never held back.
    if not urgent and (questions := vaccines_first(turn, state, facts)):
        return questions
    before = turn.store.outcome_before(check)
    turn.store.complete_assessment(check, outcome, turn.engine.version)
    if urgent:
        turn.alert("emergency", "Emergency result", state, level="bad", key=f"emergency:{check}")
    turn.move(stage="done", pending=None)
    turn.audit("completed_assessment", child_id=child_id, detail=f"{check} {outcome.colour}")
    data = shown(turn, state, outcome, facts)
    replies = changed(turn, state, before, outcome.colour)
    checkin = schedule_checkin(turn, state, outcome, covered=not data.get("not_covered", False))
    follow = data.get("follow_up")
    if checkin and data.get("footer") and follow and follow.get("lines"):
        # One timing line: when Shalamar will check, and the 72 hours.
        follow["lines"][0] = f"{(checkin.text or '').strip()} {follow['lines'][0]}"
        checkin = None
    replies.append(Reply("result", data=data))
    if checkin:
        replies.append(checkin)
    if not urgent:
        replies += immunisation_advice(turn, child_id, facts)
        replies += supplements(turn, child_id, facts)
        replies += locked.note(turn, child_id)
    return replies


def shown(turn: Turn, state: Place, outcome: Result, facts: dict[str, Any]) -> dict[str, Any]:
    """The result as the family reads it, with the child's name."""
    child_id, check = in_check(state)
    data = format_result(outcome, turn.engine, facts)
    if not_covered(turn.engine, facts, outcome):
        # Nothing the guideline checks was present, so "care at home" would claim more than the
        # assessment showed.
        block = turn.engine.rules["not_covered"]
        action = block["action"]
        # A problem it cannot assess was named, and the parent was told to come in today: the result
        # says so too, not "if you are worried".
        named = other_problem(turn.engine, turn.store.parent_words(check))
        if named and block.get("action_named"):
            action = block["action_named"].format(quote=named)
        data.update(header=block["header"], action=action, not_covered=True)
    child = turn.store.get_child(child_id)
    return personal_result(data, outcome, turn.engine, facts, child.label if child else None)


def changed(turn: Turn, state: Place, before: str | None, now: str) -> list[Reply]:
    """This check had an outcome before the family corrected an answer. The one change worth a word to
    the family: a correction must never quietly talk them out of going to emergency. Anything else, the
    new result says for itself."""
    if not before or before == now:
        return []
    child_id, check = in_check(state)
    turn.audit("outcome_changed", child_id=child_id, detail=f"{check} {before}->{now}")
    if before != "pink":
        return []
    return [
        Reply(
            "note",
            "Updated recommendation, based on your change. "
            "If you are still worried, take your child to Shalamar "
            "emergency anyway.",
        )
    ]


def vaccines_first(turn: Turn, state: Place, facts: dict[str, Any]) -> list[Reply]:
    """The vaccine questions, each asked once per check, before a home-care or
    seen-today result. They never change the result."""
    asked = state["retried"]
    child_id, _ = in_check(state)
    if "immunisation_up_to_date" not in facts and "pre:immunisation" not in asked:
        turn.move(retried=asked | {"pre:immunisation"})
        q = prompts.immunisation_question(turn, child_id, facts)
        if q:
            turn.move(stage="immunisation", pending=None)
            return [q]
    return []


def immunisation_advice(turn: Turn, child_id: str, facts: dict[str, Any]) -> list[Reply]:
    """What the vaccine answer means, given with the result rather than before it."""
    block = turn.engine.rules.get("immunisation")
    answer = facts.get("immunisation_up_to_date", "missing")
    if not block or answer not in (True, False):
        return []
    if answer is False:
        child = turn.store.get_child(child_id)
        return [Reply("advice", block["behind"].format(name=child.label if child else "your child"))]
    through = facts.get("immunisation_through") or 0
    later = [d for d in block["schedule"] if d["age_months"] > through]
    return [Reply("advice", block["up_to_date"].format(next=later[0]["when"]) if later else block["complete"])]


def supplements(turn: Turn, child_id: str, facts: dict[str, Any]) -> list[Reply]:
    """IMNCI p.11: vitamin A every 6 months from 6 months, deworming every
    6 months from 1 year. A reminder, not a question."""
    block = turn.engine.rules.get("supplements")
    age = facts.get("age_months")
    if not block or age is None or age < block["vitamin_a_from_months"]:
        return []
    child = turn.store.get_child(child_id)
    name = child.label if child else "your child"
    key = "both" if age >= block["deworming_from_months"] else "vitamin_a"
    return [Reply("advice", block[key].format(name=name))]


def schedule_checkin(turn: Turn, state: Place, outcome: Result, covered: bool) -> Reply | None:
    """Plan the check-in for this result, and say when it will come."""
    child_id, check = in_check(state)
    planned = None if not covered else checkin_plan.plan(turn.engine, outcome)
    if planned is None:
        # Emergency (or nothing to check on): anything still waiting is withdrawn.
        turn.store.cancel_checkins(child_id, "newer outcome needs no check-in")
        return None
    days, questions = planned
    due = datetime.now(UTC) + timedelta(days=days)
    turn.store.add_checkin(check, turn.channel, turn.sender_id, child_id, due.isoformat(timespec="seconds"), questions)
    child = turn.store.get_child(child_id)
    text = turn.engine.rules["checkins"]["scheduled"].format(
        name=child.label if child else "your child", days=checkin_plan.days_text(days)
    )
    return Reply("note", text)
