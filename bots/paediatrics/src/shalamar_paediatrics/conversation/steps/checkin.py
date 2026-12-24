"""A check-in on a child sent home: its questions, read as in a check, and what their answers mean. When it
is sent is follow_up/checkins.py."""

from __future__ import annotations

from typing import Any

from shalamar import clock
from shalamar.replies import Reply
from shalamar.typed import _tidy
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.steps import finished, identify
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import _NEITHER, _yes_no, parse_answer
from shalamar_paediatrics.reading.commands import _PICTURE_WORDS
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.store import Place
from shalamar_paediatrics.wording.question_replies import BOOL_OPTIONS, _picture


def checkin_id(pending: str | None) -> str:
    """The check-in a `pending` of "checkin:<id>:<question number>" belongs to. The number gives
    each question its own state token (questions.state_token), so an old tap is not an answer."""
    parts = (pending or "").split(":")
    return parts[1] if len(parts) > 1 else ""


def name_of(turn: Turn, checkin: dict[str, Any]) -> str:
    """The child the check-in is about, for the family."""
    child = turn.store.get_child(checkin["child_id"])
    return child.label if child else "your child"


def close_unfinished(turn: Turn, checkin: dict[str, Any]) -> None:
    """A check-in starting over a check the family left half-way: that check is closed as
    abandoned, as when they choose to start again, rather than left "in progress" for good.
    (A check still under way never gets here: checkins.run_due waits for it.)"""
    state: Place = turn.place() or {}
    aid = state.get("assessment_id")
    if aid and aid != checkin["assessment_id"] and state.get("stage") not in (None, "done", "checkin", "checkin_wait"):
        turn.store.abandon_assessment(aid)


def wait(turn: Turn, checkin: dict[str, Any]) -> None:
    """A template went out: the family's next message starts the questions."""
    close_unfinished(turn, checkin)
    turn.move(
        stage="checkin_wait",
        pending=f"checkin:{checkin['id']}:0",
        child_id=checkin["child_id"],
        assessment_id=checkin["assessment_id"],
        pending_change=None,
    )
    turn.store.update_checkin(
        checkin["id"],
        status="sent",
        sent_at=clock.stamp(),
        note="sent as a WhatsApp template",
    )


def start(turn: Turn, checkin: dict[str, Any]) -> list[Reply]:
    """The opening line and first question, when a check-in falls due."""
    turn.store.update_checkin(checkin["id"], status="sent", sent_at=clock.stamp())
    name = name_of(turn, checkin)
    close_unfinished(turn, checkin)
    turn.move(
        stage="checkin",
        pending=f"checkin:{checkin['id']}:0",
        child_id=checkin["child_id"],
        assessment_id=checkin["assessment_id"],
        pending_change=None,
    )
    replies = [
        Reply("note", turn.engine.rules["checkins"]["opening"].format(name=name)),
        *question(turn, checkin, name),
    ]
    turn.audit("checkin_sent", child_id=checkin["child_id"], detail=checkin["assessment_id"])
    turn.log(None, replies)
    return replies


def first_question(turn: Turn, state: Place) -> list[Reply]:
    """After a template: whatever they replied, the questions begin."""
    checkin = turn.store.get_checkin(checkin_id(state["pending"]))
    if checkin is None:
        turn.move(stage="done", pending=None)
        return identify.begin(turn)
    turn.move(stage="checkin")
    return question(turn, checkin, name_of(turn, checkin))


def picture(turn: Turn, checkin: dict[str, Any]) -> str | None:
    """The picture or clip for the check-in question waiting: its sign's, if it has one."""
    q = checkin["questions"][len(checkin["answers"])]
    spec = turn.engine.signs.get(q.get("sign", ""))
    return _picture(spec) if spec else None


def question(turn: Turn, checkin: dict[str, Any], name: str) -> list[Reply]:
    """The next question, with its picture or clip offered on a button, as in the check."""
    q = checkin["questions"][len(checkin["answers"])]
    replies = []
    image = picture(turn, checkin)
    if image:
        block = turn.engine.rules["picture"]
        video = image.lower().endswith(".mp4")
        replies.append(
            Reply(
                "offer",
                block["video_offer" if video else "offer"],
                {"options": [{"id": "show picture", "label": block["video_option" if video else "option"]}]},
            )
        )
    replies.append(Reply("question", q["text"].format(name=name), {"options": list(BOOL_OPTIONS)}))
    return replies


def answer(turn: Turn, state: Place, text: str) -> list[Reply]:
    """The answer to a check-in's question: the next one, or how the child is doing."""
    checkin = turn.store.get_checkin(checkin_id(state.get("pending")))
    if checkin is None:
        turn.move(stage="done", pending=None)
        return finished.answer(turn, state, text)
    name = name_of(turn, checkin)
    if _tidy(text) in _PICTURE_WORDS and (image := picture(turn, checkin)):
        return [Reply("picture", data={"image": image})]
    said, unclear = read(turn, state, checkin, text)
    if unclear:
        return [Reply("note", unclear), *question(turn, checkin, name)[-1:]]

    questions, answers = checkin["questions"], dict(checkin["answers"])
    answers[questions[len(answers)]["key"]] = said
    # A question with `skip_if` is not asked when that earlier answer was yes: counted as fine.
    while len(answers) < len(questions) and answers.get(questions[len(answers)].get("skip_if", "")) is True:
        skipped = questions[len(answers)]
        answers[skipped["key"]] = skipped["improved_if"] == "yes"
    level = checkin_plan.score(questions, answers)
    turn.store.update_checkin(checkin["id"], answers=answers)
    if level != "pink" and len(answers) < len(questions):
        checkin["answers"] = answers
        # Each question has its own name in `pending`, so its buttons carry their own token
        # (state_token): a second tap on the last question's "No" is not taken as the answer
        # to this one.
        turn.move(pending=f"checkin:{checkin['id']}:{len(answers)}")
        return question(turn, checkin, name)
    # Finished - or a sign that means emergency now, which ends it at once.
    return finish(turn, checkin, level, name)


def read(turn: Turn, state: Place, checkin: dict[str, Any], text: str) -> tuple[bool | None, str]:
    """The answer to the question waiting (None: not sure), and what to say instead when it is unclear.

    A danger sign takes only a clear answer here too, as in the check: "no he had a seizure" is asked
    again, and unclear twice counts as not sure (an emergency)."""
    asked = checkin["questions"][len(checkin["answers"])]
    spec = turn.engine.signs.get(asked.get("sign", ""), {})
    if spec.get("strict_answer") and not parse_answer(spec, text)[1]:
        unclear = f"unclear:checkin:{asked['key']}"
        if unclear in state["retried"]:
            turn.audit("unclear_danger_sign", detail=f"checkin {asked['key']}")
            return None, ""
        turn.move(retried=state["retried"] | {unclear})
        return None, "Sorry, I did not follow. Please tap an option: Yes, No or Not sure."
    said = _yes_no(text)
    if said is _NEITHER:
        return None, "Sorry - yes, no, or not sure?"
    return (said if isinstance(said, bool) else None), ""


def finish(turn: Turn, checkin: dict[str, Any], level: str, name: str) -> list[Reply]:
    """The check-in is over: kept, staff alerted unless the child is better, and the family told."""
    turn.store.update_checkin(checkin["id"], status="answered", outcome=level, answered_at=clock.stamp())
    turn.move(stage="done", pending=None)
    if level != "green":
        turn.alert(
            "checkin",
            "Check-in: not improving" + (", emergency now" if level == "pink" else ""),
            None,
            level="bad" if level == "pink" else "warn",
            child_id=checkin["child_id"],
            assessment_id=checkin["assessment_id"],
            key=f"checkin:{checkin['id']}",
        )
    turn.audit("checkin_answered", child_id=checkin["child_id"], detail=f"{checkin['assessment_id']} {level}")
    return [better(turn, checkin, name) if level == "green" else not_improving(turn, level, name)]


def better(turn: Turn, checkin: dict[str, Any], name: str) -> Reply:
    """The child is better, with what the booklet adds for what they had."""
    block = turn.engine.rules["checkins"]
    lines = [block["improved"].format(name=name)]
    mine = {q["key"] for q in checkin["questions"]}
    lines += [
        entry["improved_text"].format(name=name)
        for entry in block["by_classification"].values()
        if entry.get("improved_text") and any(q["key"] in mine for q in entry.get("questions", []))
    ]
    return Reply("advice", "\n\n".join([*lines, prompts.liability(turn.engine)]))


def not_improving(turn: Turn, level: str, name: str) -> Reply:
    """The child is not better: a result, under the same headline as a check's (it has agreed Urdu)."""
    block, words = turn.engine.rules["checkins"], turn.engine.rules["result"]
    return Reply(
        "result",
        data={
            "colour": level,
            "header": words["headline"][level].format(name=name),
            "emoji": words.get("emoji", {}).get(level, ""),
            "location": dict(words.get("location") or {}) or None,
            "action": f"{block['not_improved'][level].format(name=name)}\n\n{prompts.liability(turn.engine)}",
            "reasons": [],
            "notes": [],
            "escalated": False,
            "advice": None,
            "follow_up": None,
            "checkin": True,
            "tier": turn.engine.tiers[level].get("id"),
        },
    )
