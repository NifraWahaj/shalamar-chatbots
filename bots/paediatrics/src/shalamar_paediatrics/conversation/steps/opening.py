"""What is wrong, in the parent's own words, and whether the child swallowed something harmful or was hurt."""

from __future__ import annotations

from shalamar.replies import Reply
from shalamar.typed import _tidy
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import emergency, identify, next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import _yes_no
from shalamar_paediatrics.reading.symptoms import (
    _HEALTH_WORDS,
    names_a_checked_symptom,
    opened_by_words,
    other_problem,
    said_symptoms,
)
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import Child, Place, in_check

NOT_ABOUT_HEALTH = (
    "I can only help with {name}'s health. What is worrying you about {name} today? "
    "For example: fever, cough, loose motions, ear pain, or not feeding well."
)


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """The parent's own words about what is wrong. Recorded as the presenting complaint and shown to
    staff, and never part of the result: nothing is taken from them, so every question is asked and the
    answers alone decide. The one exception: words that mention measles or travel open those questions,
    which are otherwise not asked; they can add questions, never skip one."""
    child_id, check = in_check(state)
    child = turn.child(child_id)
    if (again := which_child(turn, state, child, text)) is not None:
        return again

    turn.store.add_parent_words(check, text)
    if injury := emergency.injury(turn, state, text):
        return injury

    retried = turn.in_place()["retried"]
    # Nothing about the child's health in it ("its raining", "hi", or text trying to give the chatbot
    # instructions): bring the parent back to the point once, so the case has their description. A
    # second message goes ahead either way, so a parent who cannot put it into words still gets every
    # question.
    if not about_health(turn.engine, text) and "opening:asked" not in retried:
        turn.move(retried=retried | {"opening:asked"})
        turn.audit("off_topic", detail=check)
        return [
            Reply("question", NOT_ABOUT_HEALTH.format(name=child.label)),
        ]

    # Nothing in the parent's words that the chatbot knows (no symptom it asks about, no problem it
    # knows it cannot assess): ask once whether the child swallowed something harmful or was hurt, so a
    # danger nobody listed ("drank kerosene") is not triaged as an ordinary illness. A yes is an
    # emergency, as an injury in the first message is.
    words = turn.store.parent_words(check)
    known = names_a_checked_symptom(turn.engine, words) or other_problem(turn.engine, words)
    if turn.engine.rules.get("harm_check") and "harm:asked" not in retried and not known:
        turn.move(stage="harm_check", retried=retried | {"harm:asked"})
        return [prompts.harm_question(turn.engine)]
    return begin_questions(turn, check)


def which_child(turn: Turn, state: Place, child: Child, text: str) -> list[Reply] | None:
    """A bare "No" here, with nothing said yet, is nearly always a late answer to "Is this about
    [child]?" (a WhatsApp reply quoting it, sent after the opening question). Check rather than guess:
    ask that again. "No" is then treated as at that question (only registered children can be checked);
    "Yes" goes back to the opening question. None: the words are about what is wrong."""
    _, check = in_check(state)
    retried = state["retried"]
    if "opening:confirm" in retried:
        picked = identify.match_child([child], text)
        turn.move(retried=retried - {"opening:confirm"})
        if picked == prompts.SOMEONE_ELSE:
            return identify.someone_else(turn)
        if picked == child.id:
            return [Reply("question", f"What has brought you here about {child.label} today?")]
        return None
    if (
        turn.store.parent_words(check)
        or _yes_no(text) is not False
        or _HEALTH_WORDS.search(_tidy(text))
        or said_symptoms(turn.engine, text)
    ):
        return None
    turn.move(retried=retried | {"opening:confirm"})
    return [prompts.who_prompt([child])]


def about_health(engine: Engine, text: str) -> bool:
    """Whether a message says anything about the child's health."""
    return bool(said_symptoms(engine, text) or _HEALTH_WORDS.search(_tidy(text)) or other_problem(engine, text))


def harm_answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """The answer to "did your child swallow or drink anything harmful, or get hurt?"."""
    harm = turn.engine.rules["harm_check"]
    _, check = in_check(state)
    read = _yes_no(text)
    said = read if read in (True, False) else None  # "not sure" or something else: unclear
    if said is None:
        if "harm:retried" in state["retried"]:
            said = True  # still unclear after asking twice: the safe answer
        else:
            turn.move(retried=state["retried"] | {"harm:retried"})
            return [Reply("note", harm["retry"]), prompts.harm_question(turn.engine)]
    if said:
        turn.audit("harm_reported", detail=check)
        turn.alert(
            "emergency", "Emergency: swallowed something harmful or hurt", state, level="bad", key=f"emergency:{check}"
        )
        return emergency.end(turn, harm["why"].format(name=turn.name_now() or "your child"))
    return begin_questions(turn, check)


def begin_questions(turn: Turn, check: str) -> list[Reply]:
    """From the parent's words to the questions. The one thing the words can do: open questions that
    are otherwise not asked (measles, travel). Never a skipped question and never an answer."""
    for sign, word in opened_by_words(turn.engine, turn.store.parent_words(check)).items():
        turn.store.record_fact(check, sign, True, "words", word)
    turn.move(stage="asking")
    # Something the guideline does not cover (an injury, a burn...): told at once to come in
    # today, and the check still goes on, since such a child can have danger signs too.
    replies: list[Reply] = []
    other = other_problem(turn.engine, turn.store.parent_words(check))
    if other and "now" in turn.engine.rules.get("out_of_scope", {}):
        replies.append(Reply("advice", turn.engine.rules["out_of_scope"]["now"].format(quote=other)))
    return [*replies, *next_question.next_step(turn)]
