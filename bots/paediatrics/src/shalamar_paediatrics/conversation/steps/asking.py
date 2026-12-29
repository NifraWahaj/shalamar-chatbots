"""The questions: reading the answer to the one that was asked, and asking it again when the answer
is unclear, unlikely or at odds with what the family wrote before."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from shalamar import translation
from shalamar.replies import _LANGUAGE, Reply
from shalamar.typed import _tidy
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import emergency, next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import _asked_source, _not_measured, _OutOfRange, parse_answer
from shalamar_paediatrics.reading.commands import _PICTURE_WORDS
from shalamar_paediatrics.reading.symptoms import _mentioned
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.logic import FROM_READING, NOT_MEASURED
from shalamar_paediatrics.rules.questions import collect_signs
from shalamar_paediatrics.store import Place, in_check
from shalamar_paediatrics.wording.question_replies import _aloud, _key, _picture
from shalamar_paediatrics.words import say

# "in 30 seconds", "half a minute", "15 sec", "آدھا منٹ": a count over part of a minute.
_PART_OF_MINUTE = re.compile(
    r"\b(sec|secs|second|seconds|half|aadha|adha|aadhe|adhe)\b|\d\s*s\b|سیکنڈ|آدھ|آدھا|آدھے", re.IGNORECASE
)
# "in 60 seconds": a full minute after all, taken as it is.
_FULL_MINUTE = re.compile(r"\b60\s*(s|sec|secs|second|seconds)\b|٦٠|۶۰", re.IGNORECASE)


@dataclass(frozen=True)
class Reading:
    """One message, read as the answer to the question that was waiting."""

    check: str  # the check's id
    sign: str
    spec: dict[str, Any]
    text: str
    value: Any  # True, False, None ("not sure"), a number, or an _OutOfRange number
    understood: bool
    retried: set[str]  # what has been asked again in this check

    @property
    def where(self) -> str:
        """The check and the question, as the Audit Log names them."""
        return f"{self.check} {self.sign}"

    @property
    def not_sure(self) -> bool:
        return self.understood and self.value is None


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """The answer to the question that was waiting, kept, and the next question; or the same one again."""
    pending = state.get("pending")
    if not pending:
        return next_question.next_step(turn)
    _, check = in_check(state)
    spec = turn.engine.signs[pending]

    # "Show picture": just the picture, as the question and its buttons are right above it.
    if _tidy(text) in _PICTURE_WORDS and _picture(spec):
        turn.audit("picture_shown", detail=f"{check} {pending}")
        return [Reply("picture", data={"image": _picture(spec)})]

    retried = state["retried"]
    # A temperature they have not measured (the button, "no", "we don't have a thermometer"): kept as
    # that, and not asked again - "not sure" is the one that is asked once more.
    if _not_measured(spec, text):
        turn.audit("not_measured", detail=f"{check} {pending}")
        turn.store.record_fact(check, pending, None, NOT_MEASURED)
        return next_question.next_step(turn)

    value, understood = parse_answer(spec, text)
    read = Reading(check, pending, spec, text, value, understood, retried)
    # In this order: the first with something to say is the reply.
    for doubt in (part_of_a_minute, too_few_breaths, denied_after_mentioning, how_to_look, show_when_unsure):
        if (again := doubt(turn, state, read)) is not None:
            return again
    if not understood and (again := not_understood(turn, state, read)) is not None:
        return again

    # Which kind of "asked" this was decides how far it can be relied on. A parent reporting
    # something they can simply see is not the same as a parent performing a technique taught in
    # one message, and the rulebook prices those differently.
    turn.store.record_fact(check, pending, value if understood else None, _asked_source(spec))
    # A reading that answers another question by itself (99.5 °F or above is fever): it is not asked.
    opens = spec.get("opens")
    if opens and understood and value is not None and value >= opens["at_least"]:
        turn.store.record_fact(check, opens["sign"], True, FROM_READING)
    return next_question.next_step(turn)


def how_to(sign: str, spec: dict[str, Any]) -> Reply:
    """How to do the check this question asks for, in the rulebook's words, with its recording."""
    said: dict[str, Any] = {}
    _aloud(said, _key(spec["retry"], f"{sign}.retry"))
    return Reply("instruction", translation.sign(sign, "retry", " ".join(spec["retry"].split()), _LANGUAGE.get()), said)


def part_of_a_minute(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """A count over part of a minute ("20 in 30 seconds"). Taken as a full minute it would halve the
    rate and could hide fast breathing, so it is asked again with the "count one full minute" line,
    rather than multiplied: the parent may not have timed it. A nought is never asked again: no way
    of timing it gives 0 for a breathing child."""
    nought = isinstance(read.value, _OutOfRange) and read.value.value == 0
    if (
        read.spec.get("type") != "number"
        or not read.spec.get("retry")
        or nought
        or not _PART_OF_MINUTE.search(read.text)
        or _FULL_MINUTE.search(read.text)
    ):
        return None
    turn.audit("part_minute_count", detail=read.where)
    return [how_to(read.sign, read.spec), prompts.question(turn.engine, read.sign)]


def too_few_breaths(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """A breath count below the bottom of the range. A parent whose child is barely breathing, or not
    breathing, types a very small number, and answering that with "that does not look right, please
    check and send it again" argues with the worst news a parent can give and costs minutes.

    Nought is an emergency at once: no way of counting gives 0 for a child who is breathing. Between
    1 and 9 the count is taken again first, because the commonest mistake is timing fifteen or thirty
    seconds and forgetting to multiply - a child breathing a normal 40 reads as 10 over a quarter of a
    minute, and one breathing 24 reads as 6. Once the parent has been told to count a full minute and
    still reports under ten, that explanation is gone and it is treated as the emergency it is.

    The thresholds are ASSUMED. IMNCI gives no lower limit for 2-59 months: it counts fast breathing,
    not slow, because it assumes a health worker is standing in front of the child."""
    floor = read.spec.get("emergency_below")
    counted = read.value.value if isinstance(read.value, _OutOfRange) else None
    if counted is None or floor is None or counted >= floor:
        return None
    recount = read.spec.get("recount_above")
    if recount is not None and counted > recount and read.sign not in read.retried:
        turn.move(retried=read.retried | {read.sign})
        turn.audit("recount_breaths", detail=f"{read.where} counted {counted:g}")
        return [how_to(read.sign, read.spec), prompts.question(turn.engine, read.sign)]
    return emergency.too_few_breaths(turn, state, read.sign, counted)


def denied_after_mentioning(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """Mentioned, then denied: a parent who wrote "fever" at the start and now taps "No" to the fever
    question is asked once more, with their own word quoted back. Two different answers to the same
    thing is exactly where a mis-tap hides."""
    key = "recheck:" + read.sign
    if not read.understood or read.value is not False or key in read.retried:
        return None
    written = " ".join(m["text"] or "" for m in turn.store.messages(read.check) if m["direction"] == "in")
    word = _mentioned(read.spec, written)
    if not word:
        return None
    turn.move(retried=read.retried | {key})
    turn.audit("rechecked_mention", detail=f"{read.where} {{words}}", words=f"'{word}'")
    return [
        Reply("note", say("asking.confirm_mention").format(word=word)),
        *prompts.ask(turn.engine, read.sign, None),
    ]


def how_to_look(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """One nudge before accepting "not sure" on a check a parent could make. Escalating because they
    did not know HOW to look is a referral we created ourselves; escalating after they looked is a
    real one."""
    if not read.not_sure or not read.spec.get("retry") or read.sign in read.retried:
        return None
    turn.move(retried=read.retried | {read.sign})
    return [how_to(read.sign, read.spec), prompts.question(turn.engine, read.sign, image=_picture(read.spec))]


def show_when_unsure(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """ "Not sure" on a question with a picture: asked once more, with the picture. Never on a danger
    sign: an unsure danger sign is an emergency at once, and nothing may delay that."""
    if (
        not read.not_sure
        or not _picture(read.spec)
        or read.sign in read.retried
        or read.sign in danger_signs(turn.engine)
    ):
        return None
    turn.move(retried=read.retried | {read.sign})
    turn.audit("picture_after_unsure", detail=read.where)
    words = turn.engine.rules["picture"]["video_unsure" if read.spec.get("video") else "unsure"]
    return [Reply("note", words), prompts.question(turn.engine, read.sign, image=_picture(read.spec))]


def not_understood(turn: Turn, state: Place, read: Reading) -> list[Reply] | None:
    """A sentence instead of an answer: asked again, with how to answer. A danger sign answered
    unclearly twice ("no he is having fits", then something just as mixed) counts as not sure, which
    for a danger sign is an emergency: a parent is never left going round the same question. So does a
    question the rulebook says it of (`unclear_twice`: the temperature). None: it counts as not sure."""
    danger = read.sign in danger_signs(turn.engine)
    if danger or read.spec.get("unclear_twice") == "not sure":
        unclear = "unclear:" + read.sign
        if unclear in read.retried:
            if danger:
                turn.audit("unclear_danger_sign", detail=read.where)
            return None
        turn.move(retried=read.retried | {unclear})
    if isinstance(read.value, _OutOfRange):
        # They did send a number; it is just not one this question can take. The reply does NOT
        # quote the range: the bottom of the breath count is 10, and a parent whose child is not
        # breathing types 0.
        hint = say("retry.not_right")
    elif read.spec["type"] == "number":
        hint = read.spec.get("unclear") or say("retry.need_number")
    else:
        hint = say("retry.tap_option")
    return [Reply("note", hint), prompts.question(turn.engine, read.sign)]


def danger_signs(engine: Engine) -> set[str]:
    """Every question the general danger signs rest on, the "last 6 hours" one included."""
    return set(collect_signs(engine.derived.get("any_danger_sign", {}), engine))
