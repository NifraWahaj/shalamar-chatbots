""" "Is anything else worrying you about your child?".

    uv run pytest tests/features/test_anything_else.py

Asked last, after every guideline question, unless the result is already an emergency. Yes is an
emergency, recorded as outside the guideline (OTHER_WORRY); no leaves the result as it was.
"""

from helpers import born, e

from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
QUESTION = "Is anything else worrying you about your child?"


def play(conv, phone, worry, yes=()):
    """A check where the signs in `yes` are present, answering `worry` to the last question.
    Returns (every question asked, the result)."""
    store = conv.store
    store.register_child(store.household_for(CH, phone), "Sana", dob=born(48))
    conv.greeting(CH, phone)
    out = conv.handle(CH, phone, "yes")
    out += conv.handle(CH, phone, "she has a cough")
    for _ in range(60):
        state = store.get_conversation(CH, phone) or {}
        if state.get("stage") == "immunisation":
            out += conv.handle(CH, phone, "yes")
            continue
        if state.get("stage") != "asking":
            break
        sign = state["pending"]
        spec = conv.engine.signs[sign]
        if sign == "other_worry":
            reply = worry
        elif spec["type"] == "number":
            reply = "30" if sign == "breaths_per_minute" else "no" if spec.get("unit") == "temperature" else "2"
        else:
            present = sign in yes
            reply = "yes" if present == (spec.get("polarity", "yes") == "yes") else "no"
        out += conv.handle(CH, phone, reply)
    asked = [r.text for r in out if r.kind in ("question", "choice")]
    result = next((r.data for r in out if r.kind == "result"), {})
    return asked, result


def test_anything_else(check, tmp_path):
    conv = Conversation(e, SQLiteStore(tmp_path / "a.db"), require_enrolment=False)

    asked, result = play(conv, "923000006001", "no")
    check("asked at the end of a check", QUESTION in asked, True)
    check("after every guideline question", asked.index(QUESTION) >= len(asked) - 2, True)
    check("no: the result stands", result.get("colour"), "green")

    asked, result = play(conv, "923000006002", "yes")
    check("yes: an emergency", result.get("colour"), "pink")
    check("said to be outside the guideline", [r["name"] for r in result.get("reasons", [])], ["other worry"])
    aid = conv.store.history(conv.store.children(conv.store.household_for(CH, "923000006002"))[0].id)[0].id
    check("recorded as the parent's answer", conv.store.sources(aid).get("other_worry"), "asked_parent")

    asked, result = play(conv, "923000006003", "yes", yes={"convulsions"})
    check("already an emergency: not asked", (QUESTION in asked, result.get("colour")), (False, "pink"))


def test_yes_and_no_only(check, tmp_path):
    conv = Conversation(e, SQLiteStore(tmp_path / "b.db"), require_enrolment=False)
    reply = prompts.question(conv.engine, "other_worry")
    check("Yes and No, no Not sure", [o["label"] for o in reply.data["options"]], ["Yes", "No"])
    check("other questions keep Not sure", len(prompts.question(conv.engine, "convulsions").data["options"]), 3)
