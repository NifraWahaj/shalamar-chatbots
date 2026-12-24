"""Which child it is about: the registered children are offered, and the check opens for the one picked."""

from __future__ import annotations

from datetime import UTC, date, datetime

from shalamar import access as acc
from shalamar import codes
from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import locked, next_question
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import parse_answer
from shalamar_paediatrics.reading.commands import _is_greeting
from shalamar_paediatrics.store import Child, Place

# Upper bound of the guideline. Below 2 months the rules route the child out themselves; above 5 years
# there is nothing to assess against, so the conversation says so rather than pretending to triage.
MAX_AGE_MONTHS = 60
_SOMEONE_ELSE_WORDS = {
    "someone else",
    "other",
    "another",
    "another child",
    "new",
    "someone new",
    "add a new child",
    "add new child",
    "new child",
    "add child",
    "add",
}


def opening_lines(turn: Turn) -> list[Reply]:
    """The greeting without recording it: for replies that handle() records itself (after a
    code), so the record does not hold it twice."""
    intro = Reply("note", "I work out how urgently your child needs to be seen. I do not diagnose.")
    return [intro, *begin(turn)]


def opening_for(turn: Turn, child_id: str) -> list[Reply]:
    """The opening lines when the family's code named the child: straight into that child's check."""
    turn.store.discard_unattached(turn.channel, turn.sender_id)
    turn.clear()
    return [
        Reply("note", "I work out how urgently your child needs to be seen. I do not diagnose."),
        *start_for(turn, child_id),
    ]


def begin(turn: Turn) -> list[Reply]:
    """A new check: which child is it about? Anything said before an earlier start that never reached a
    child belongs to no check and is dropped (a greeting appeared twice in a chat)."""
    turn.store.discard_unattached(turn.channel, turn.sender_id)
    kids = locked.usable(turn)
    turn.clear()

    if not kids and turn.store.children(turn.household()):
        # Every child on the list still has a code waiting: the code names the child.
        return [Reply("question", "Send the code Shalamar gave you for your child to start.")]

    if not kids:
        # A number with no child on the list: only Shalamar adds children.
        return not_on_record(turn)

    turn.move(stage="identify")
    return [prompts.who_prompt(kids)]


def not_on_record(turn: Turn) -> list[Reply]:
    """A child Shalamar has not registered for the chatbot. Families
    cannot add children themselves - only Shalamar can, on the staff
    portal - so this child is not assessed: they
    are told to come in today, or call to have the child added."""
    turn.audit("child_not_on_record")
    turn.clear()
    return [
        Reply(
            "note",
            "This chatbot can only check children Shalamar has registered. "
            "Please bring them to Shalamar to be seen today, or call "
            "042-111-205-205 to have them added.",
        )
    ]


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """The child picked: their check opens. Otherwise the list again."""
    kids = locked.usable(turn)
    picked = match_child(kids, text)

    if picked == prompts.SOMEONE_ELSE:
        return someone_else(turn)

    if picked is None:
        # A greeting is not a failed answer. Re-offer the list without
        # correcting someone who was only saying hello.
        if _is_greeting(text):
            return [prompts.who_prompt(kids)]
        if codes.codes_in(text):
            # A six-digit code that is no child's (a right one was taken before this).
            return [Reply("note", acc.WRONG_CODE), prompts.who_prompt(kids)]
        return [Reply("note", "Sorry, I did not catch which child that was."), prompts.who_prompt(kids)]

    return start_for(turn, picked)


def someone_else(turn: Turn) -> list[Reply]:
    """Not one of the children offered: told only registered children can be checked. A registered
    child whose code is still to be sent is named first, with how to unlock them (the agreed
    child_codes lines)."""
    waiting = locked.note(turn, None)
    if waiting:
        return [*waiting, prompts.who_prompt(locked.usable(turn))]
    return not_on_record(turn)


def match_child(kids: list[Child], text: str) -> str | None:
    """Accept a number from the list, a name, or a request for someone else."""
    t = text.strip().lower()
    if not t:
        return None
    if t in _SOMEONE_ELSE_WORDS or t == prompts.SOMEONE_ELSE:
        return prompts.SOMEONE_ELSE
    # "Is this about Ayesha?" answered yes or no.
    if len(kids) == 1:
        said, understood = parse_answer({"type": "bool", "polarity": "yes"}, text)
        if understood and said is True:
            return kids[0].id
        if understood and said is False:
            return prompts.SOMEONE_ELSE
    if t.isdigit():
        i = int(t) - 1
        if 0 <= i < len(kids):
            return kids[i].id
        if i == len(kids):
            return prompts.SOMEONE_ELSE
        return None
    for k in kids:
        if k.id == text or k.label.lower() == t:
            return k.id
    # Part of a name, but not a greeting or a short word: "hi" is not Hira, "no" is not Noor.
    if _is_greeting(text) or len(t) < 3:
        return None
    matches = [k for k in kids if t in k.label.lower() or k.label.lower() in t]
    return matches[0].id if len(matches) == 1 else None


def too_old(turn: Turn, child: Child) -> list[Reply]:
    """A child aged 5 or over: outside the guideline, so no check. Staff are told, as the
    family may still need a call and the child's record may need updating."""
    turn.clear()
    turn.audit("too_old", child_id=child.id)
    turn.alert(
        "too_old",
        "A child aged 5 or over was brought to the chatbot, which covers under-5s only",
        None,
        child_id=child.id,
        key=f"too_old:{child.id}:{datetime.now(UTC):%Y%m%d}",
    )
    return [
        Reply(
            "note",
            f"This assessment follows a guideline written for "
            f"children under 5, and {child.label} is older than "
            f"that, so it would not be the right tool here.",
        ),
        Reply(
            "note",
            f"Please bring {child.label} to Shalamar to be seen. If something seems urgent, go to Shalamar "
            "emergency now or call 1122.",
        ),
    ]


def start_for(turn: Turn, child_id: str) -> list[Reply]:
    """A child is settled; open an assessment and carry forward what we may."""
    child = turn.child(child_id)
    age_now = child.age_months()
    if (age_now is not None and age_now >= MAX_AGE_MONTHS) or fifth_birthday_passed(child.dob):
        # A registered child who has since turned 5: the age limit was once
        # checked only when an age was typed, so they went through a normal check.
        return too_old(turn, child)
    assessment = turn.store.start_assessment(child_id, turn.engine.questions_version)
    turn.audit("started_assessment", child_id=child_id, detail=assessment.id)
    turn.move(child_id=child_id, assessment_id=assessment.id, stage="opening", pending=None, retried=set())

    if age_now is not None:
        # Carried, not re-asked. Recomputed from the record so a child who
        # has since crossed an age threshold is banded correctly.
        turn.store.record_fact(assessment.id, "age_months", round(age_now, 1), "carried")
        if age_now < 2:
            # Under 2 months: outside what this chatbot covers, and always an emergency. Told
            # at once, without first asking what has brought them here.
            turn.move(stage="asking")
            return next_question.next_step(turn)

    return [Reply("question", f"What has brought you here about {child.label} today?")]


def fifth_birthday_passed(dob: str | None) -> bool:
    """Whether a child with this date of birth has had their 5th birthday, by the calendar (an
    age in months computed from days can fall just short of 60 on the birthday itself)."""
    if not dob:
        return False
    try:
        born = date.fromisoformat(dob[:10])
    except ValueError:
        return False
    today = datetime.now(UTC).date()
    try:
        fifth = born.replace(year=born.year + 5)
    except ValueError:  # born on 29 February
        fifth = born.replace(year=born.year + 5, month=3, day=1)
    return today >= fifth
