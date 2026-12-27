"""A check left unfinished: whether to ask about carrying on, and the question to come back to."""

from __future__ import annotations

from datetime import datetime, timedelta

from shalamar import signup
from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import identify, locked, next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.commands import RESUME_OPTIONS, _resume_choice
from shalamar_paediatrics.store import Place, Stage, in_check
from shalamar_paediatrics.words import say


def questions_changed(turn: Turn, state: Place | None) -> bool:
    """Whether an unfinished check was started with other questions or rules than these: the
    chatbot has been updated since (`Engine.questions_version`)."""
    aid = state.get("assessment_id") if state else None
    if not state or not aid or state["stage"] in ("done", "checkin", "checkin_wait"):
        return False
    started_with = turn.store.questions_version(aid)
    return started_with != turn.engine.questions_version and turn.store.assessment_active(aid)


def start_over(turn: Turn, state: Place) -> list[Reply]:
    """The check is closed and the family told to start again; their next message starts it. A
    result it had already given stands."""
    _, aid = in_check(state)
    turn.store.abandon_assessment(aid)
    turn.clear()
    turn.audit("ended_by_update", child_id=state.get("child_id") or "", detail=aid)
    return [Reply("note", signup.WORDS["updated"])]


def long_gap(turn: Turn, state: Place) -> bool:
    """Long enough since the last message to be worth asking about.

    This decides whether to ASK, not what to do - asking after a gap
    that turns out to be the same illness costs a parent one tap, while
    deciding wrongly either loses their answers or mixes two illnesses
    together. Only part-finished assessments qualify: one that already
    produced an outcome is not resumed anyway.
    """
    hours = turn.engine.rules.get("conversation", {}).get("ask_after_hours")
    if not hours or state.get("stage") in (
        None,
        "done",
        "resuming",
        "switch",
        "immunisation",
        "checkin",
        "checkin_wait",
    ):
        return False
    stamp = state.get("updated_at")
    if not stamp:
        return False
    try:
        last = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    return (datetime.now(last.tzinfo) - last) > timedelta(hours=hours)


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """Their answer to "carry on, or start again?"."""
    choice = _resume_choice(text)

    if choice == "fresh":
        turn.audit("resume_declined")
        # The unfinished one is closed, not left "in progress" on the staff pages for good.
        if aid := state.get("assessment_id"):
            turn.store.abandon_assessment(aid)
        turn.clear()
        return identify.begin(turn)

    if choice == "continue":
        turn.audit("resumed")
        back: Stage = state.get("paused_stage") or "asking"
        turn.move(stage=back, paused_stage=None)
        return [Reply("note", say("resume.carrying_on")), *ask_again(turn, {**state, "stage": back})]

    return [
        Reply(
            "choice",
            say("resume.ask"),
            {"options": list(RESUME_OPTIONS)},
        )
    ]


def ask_again(turn: Turn, state: Place) -> list[Reply]:
    """The question of the step they left, as that step asks it: never the next medical question
    at an earlier step, where its answer would be read as something else."""
    stage = state["stage"]
    if stage == "identify":
        return [prompts.who_prompt(locked.usable(turn))]
    if stage == "opening" and "opening:confirm" in state["retried"]:
        return [prompts.who_prompt([turn.child(in_check(state)[0])])]
    if stage == "opening":
        name = turn.name_now() or say("child.unnamed")
        return [Reply("question", say("opening.what_brought").format(name=name))]
    if stage == "harm_check":
        return [prompts.harm_question(turn.engine)]
    if stage == "asking" and (pending := state.get("pending")):
        return prompts.ask(turn.engine, pending, None)
    if stage == "asking":
        return next_question.next_step(turn)
    return identify.begin(turn)


def carry_on(turn: Turn, state: Place | None) -> list[Reply]:
    """After "urdu" / "english": the chatbot speaks next, in the new language, so the parent
    is not left waiting. With no check under way, one starts; in the middle of one, the
    question on screen is asked again."""
    if state is None or state["stage"] == "done":
        if state is not None:
            turn.clear()
        return identify.begin(turn)
    stage = state["stage"]
    if stage == "asking" and (pending := state.get("pending")):
        return prompts.ask(turn.engine, pending, None)
    if stage == "harm_check":
        return [prompts.harm_question(turn.engine)]
    if stage == "opening":
        name = turn.name_now() or say("child.unnamed")
        return [Reply("question", say("opening.what_brought").format(name=name))]
    return []
