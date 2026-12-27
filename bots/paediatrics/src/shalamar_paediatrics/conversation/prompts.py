"""The questions of the conversation as the family sees them: which child, a question of the rulebook with its
instruction, picture and voice note, the vaccine question, and the question about harm."""

from __future__ import annotations

from typing import Any

from shalamar import translation
from shalamar.replies import _LANGUAGE, Reply
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.questions import question_text
from shalamar_paediatrics.store import Child
from shalamar_paediatrics.wording.question_replies import BOOL_OPTIONS, _aloud, _bool_options, _key
from shalamar_paediatrics.wording.results import _join, _vaccines_due
from shalamar_paediatrics.words import say

# The answer that a check is about none of the children offered.
SOMEONE_ELSE = "__other__"
# WhatsApp's limits for a button's words and a list row's (Meta's documentation, 22 Dec 2026).
BUTTON_MAX = 20
ROW_MAX = 24


def liability(engine: Engine) -> str:
    """The short liability line said on every result (the result footer)."""
    return str(engine.rules.get("result", {}).get("footer", ""))


def who_prompt(kids: list[Child]) -> Reply:
    """Only the children Shalamar registered are offered. With one, the question
    is a yes/no confirmation; "No" (or typing "someone else") is told that only
    registered children can be checked."""
    if len(kids) == 1:
        k = kids[0]
        return Reply(
            "choice",
            say("identify.is_this").format(child=describe(k)),
            {"options": [{"id": k.id, "label": say("answer.yes")}, {"id": SOMEONE_ELSE, "label": say("answer.no")}]},
        )
    return Reply("choice", say("identify.who"), child_options(kids))


def child_options(kids: list[Child]) -> dict[str, Any]:
    """One option per child, "Ali (8 months)", within WhatsApp's limits as the family will
    see it (in its language, with any right-to-left mark): a button holds 20 characters, a row of a
    list 24, the line under a row 72. When a child's name and age do not fit a button, the
    question is a list; a row they do not fit either is the name, with the age under it, and
    a name over 24 characters is cut to 23 and "…"."""
    language = _LANGUAGE.get()

    def shown(text: str) -> int:
        return len(translation.right_to_left(translation.say(text, language)))

    labels = [describe(k) for k in kids]
    if all(shown(label) <= BUTTON_MAX for label in labels):
        return {"options": [{"id": k.id, "label": label} for k, label in zip(kids, labels, strict=True)]}
    options = []
    for k, label in zip(kids, labels, strict=True):
        age = age_words(k)
        if shown(label) <= ROW_MAX or age is None:
            name = label
            option = {"id": k.id}
        else:
            name = k.label
            option = {"id": k.id, "description": translation.units(age, language)}
        if shown(name) > ROW_MAX:
            name = name[: ROW_MAX - 1].rstrip() + "…"
        options.append({**option, "label": name})
    return {"options": options, "list": True}


def describe(child: Child) -> str:
    """ "Ali (8 months)"."""
    age = age_words(child)
    return say("child.with_age").format(name=child.label, age=age) if age else child.label


def age_words(child: Child) -> str | None:
    """ "3 weeks", "11 months", "2 years"; None when the date of birth is not known."""
    age = child.age_months()
    if age is None:
        return None
    if age < 1:
        weeks = max(1, round(age * 30.4 / 7))
        return f"{weeks} {'week' if weeks == 1 else 'weeks'}"
    if age < 24:
        months = round(age)
        return f"{months} {'month' if months == 1 else 'months'}"
    return f"{int(age // 12)} years"


def harm_question(engine: Engine) -> Reply:
    """ "Did your child swallow or drink anything harmful, or get hurt?"."""
    harm = engine.rules["harm_check"]
    return Reply(
        "question",
        harm["question"],
        {"options": [{"id": "yes", "label": harm["option_yes"]}, {"id": "no", "label": harm["option_no"]}]},
    )


def immunisation_question(turn: Turn, child_id: str, facts: dict[str, Any]) -> Reply | None:
    """Ask whether the vaccines due by this age have been given.

    Not again for a child already confirmed up to date for the doses due at this age.
    """
    block = turn.engine.rules.get("immunisation")
    if not block:
        return None
    due = _vaccines_due(block, facts.get("age_months"))
    if not due:
        return None
    through = due[-1]["age_months"]
    for past in turn.store.history(child_id):
        if (
            past.facts.get("immunisation_up_to_date") is True
            and (past.facts.get("immunisation_through") or -1) >= through
        ):
            return None
    child = turn.store.get_child(child_id)
    return Reply(
        "question",
        block["question"].format(
            name=child.label if child else say("child.unnamed"), due=_join([d["when"] for d in due])
        ),
        {"options": list(BOOL_OPTIONS)},
    )


def ask(engine: Engine, sign_id: str, module_id: str | None) -> list[Reply]:
    """`module_id` is passed only the first time a section is entered,
    so the section heading appears once rather than before every question."""
    replies = []
    if module_id:
        module = next((m for m in engine.modules if m["id"] == module_id), None)
        if module and module.get("intro"):
            replies.append(Reply("section", translation.intro(module_id, module["intro"], _LANGUAGE.get())))
    spec = engine.signs[sign_id]
    block = engine.rules["picture"]
    # With a clip, the picture always shown with the question gives way to it.
    asked = question(engine, sign_id, image=None if spec.get("video") else spec.get("image"))
    if spec.get("instruction"):
        english = " ".join(spec["instruction"].split())
        said: dict[str, Any] = {}
        _aloud(said, _key(spec["instruction"], f"{sign_id}.instruction"))
        if asked.data.get("audio"):
            # The question's voice note says the instruction first (voice_first): it goes before
            # the instruction (reply_items.to_items), and a section heading stays apart.
            said["voiced_by_next"] = True
        replies.append(Reply("instruction", translation.sign(sign_id, "instruction", english, _LANGUAGE.get()), said))
    # A picture or clip offered rather than shown: a near-empty message with one button, sent
    # just under the question (reply_items.to_items), so an offer does not come before every
    # question. It rides on the question, which stays the last reply.
    if spec.get("video"):
        asked.data["offer"] = {
            "text": block["video_offer"],
            "options": [{"id": "show picture", "label": block["video_option"]}],
        }
    elif spec.get("picture") and not spec.get("image"):
        asked.data["offer"] = {
            "text": block["offer"],
            "options": [{"id": "show picture", "label": block["option"]}],
        }
    replies.append(asked)
    return replies


def question(engine: Engine, sign_id: str, image: str | None = None) -> Reply:
    """The question itself, with its buttons, and its picture and recording if it has them."""
    spec = engine.signs[sign_id]
    data: dict[str, Any] = {"options": _bool_options(spec)} if spec["type"] == "bool" else {}
    # A visual aid, where the rulebook names one for this sign. Shown with
    # the question rather than instead of it - the words still have to
    # stand on their own for anyone who cannot load the picture.
    if image:
        data["image"] = image
    # The same question read aloud, for a family who asked for that. It rides beside the
    # picture rather than replacing it, and a missing recording costs nothing.
    _aloud(data, _key(spec["question"], sign_id))
    text = translation.sign(sign_id, "question", question_text(engine, sign_id), _LANGUAGE.get())
    return Reply("question", text, data)
