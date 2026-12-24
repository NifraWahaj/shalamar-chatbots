"""A check left unfinished across an update: started again only if its questions or rules changed, and
never at the cost of a result already given.

uv run pytest bots/paediatrics/tests/features/test_after_an_update.py
"""

import copy

import pytest
import yaml
from helpers import OnWhatsApp

from shalamar import signup, staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import RULES_PATH, Engine
from shalamar_paediatrics.store import SQLiteStore

CH, MUM = "whatsapp", "923000006001"
START_AGAIN = signup.WORDS["updated"]


@pytest.fixture
def updated(tmp_path):
    """The chatbot as it is after an update that made this change to the rulebook."""

    def with_change(change):
        rules = copy.deepcopy(yaml.safe_load(RULES_PATH.read_text(encoding="utf-8")))
        change(rules)
        path = tmp_path / "changed.yaml"
        path.write_text(yaml.safe_dump(rules, allow_unicode=True), encoding="utf-8")
        return Engine(path)

    return with_change


@pytest.fixture
def conv(tmp_path):
    store = SQLiteStore(tmp_path / "update.db")
    store.register_child(store.household_for("phone", MUM), "Sana", dob="2024-01-01")
    c = Conversation(Engine(), store, require_enrolment=False)
    c.greeting(CH, MUM)
    return c


def answer_until(conv, stage, reply="yes", worry="she has a cough"):
    for _ in range(80):
        state = conv.store.get_conversation(CH, MUM)
        if state["stage"] == stage and (stage != "asking" or state["pending"]):
            return state
        said = {"identify": "yes", "opening": worry, "harm_check": "no"}
        conv.handle(CH, MUM, said.get(state["stage"], reply))
    raise AssertionError(f"never reached {stage}")


def states(conv):
    return [r["state"] for r in conv.store.db.execute("SELECT state FROM assessment ORDER BY started_at, rowid")]


def rename_pending(pending):
    def change(rules):
        rules["signs"] = {(k + "_renamed" if k == pending else k): v for k, v in rules["signs"].items()}

    return change


def test_a_changed_question_starts_the_check_again(check, conv, updated):
    pending = answer_until(conv, "asking")["pending"]
    conv.engine = updated(lambda r: r["signs"][pending].update(question="Asked another way?"))
    check("told to start again, and nothing else", [r.text for r in conv.handle(CH, MUM, "yes")], [START_AGAIN])
    check("the old check is closed", states(conv), ["abandoned"])
    check("and recorded", conv.store.recent_audit(1)[0]["action"], "ended_by_update")
    conv.handle(CH, MUM, "Hi")
    answer_until(conv, "asking")
    check("Hi starts a new one, under the new questions", states(conv), ["abandoned", "active"])
    check("which carries on", START_AGAIN in [r.text for r in conv.handle(CH, MUM, "no")], False)


def test_a_question_that_is_gone_does_not_leave_the_family_stuck(check, conv, updated):
    pending = answer_until(conv, "asking")["pending"]
    conv.engine = updated(rename_pending(pending))
    check("told to start again", [r.text for r in conv.handle(CH, MUM, "no")], [START_AGAIN])


@pytest.mark.parametrize("stage", ["opening", "harm_check", "asking"])
def test_at_every_step_of_a_check(check, conv, updated, stage):
    answer_until(conv, stage, worry="she is not well")
    conv.engine = updated(lambda r: r["harm_check"].update(question="Another question?"))
    check(stage, [r.text for r in conv.handle(CH, MUM, "no")], [START_AGAIN])


def test_other_changes_leave_the_check_to_carry_on(check, conv, updated):
    pending = answer_until(conv, "asking")["pending"]

    def advice_and_pictures(rules):
        rules["tiers"]["green"]["action"] = "Other advice."
        rules["staff_messages"][0]["text"] = "Other words."
        rules["signs"][pending]["picture"] = "other.png"

    conv.engine = updated(advice_and_pictures)
    check("not started again", START_AGAIN in [r.text for r in conv.handle(CH, MUM, "yes")], False)
    check("still the same check", states(conv), ["active"])


def test_an_emergency_typed_after_an_update_is_answered_first(check, conv, updated):
    pending = answer_until(conv, "asking")["pending"]
    conv.engine = updated(rename_pending(pending))
    said = [r.text or "" for r in conv.handle(CH, MUM, "she is not breathing")]
    check("the emergency reply", START_AGAIN in said, False)
    check("staff alerted", "emergency" in " ".join(a["kind"] for a in conv.store.alerts()), True)


def test_a_result_already_given_stands(check, conv, updated):
    answer_until(conv, "asking")
    answer_until(conv, "done", reply="no")  # she cannot drink
    check("an emergency", conv.store.db.execute("SELECT colour, state FROM assessment").fetchone()[:], ("pink", "complete"))  # fmt: skip
    change = updated(lambda r: r["harm_check"].update(question="Another question?"))
    before = conv.engine

    conv.engine = change
    said = [r.text for r in conv.handle(CH, MUM, "back")]
    check("no going back into it under new rules", said, ["There is no earlier answer to go back to."])
    check("the family that can't get there is still helped",
          [r.text for r in conv.handle(CH, MUM, "I can't get there")], [before.rules["cannot_attend"]["pink"]])  # fmt: skip

    conv.engine = before
    conv.handle(CH, MUM, "back")
    check("reopened to change an answer", states(conv), ["active"])
    conv.engine = change
    check("then updated", [r.text for r in conv.handle(CH, MUM, "no")], [START_AGAIN])
    check("the emergency result stands", conv.store.db.execute("SELECT colour, state FROM assessment").fetchone()[:], ("pink", "complete"))  # fmt: skip


def test_before_an_update_a_check_can_be_finished(check, conv):
    conv = OnWhatsApp(conv)
    answer_until(conv, "asking")
    conv.store.save_route(MUM, bot="paediatrics", menu_open=False, finished=False)
    staff_actions.pause_everyone(conv.store, "maintenance", "Server update", finishing=True)
    not_available = conv.engine.rules["availability"]["paused_all"]
    check("the check carries on", not_available in [r.text for r in conv.handle(CH, MUM, "yes")], False)
    check("but is not started again", [r.text for r in conv.handle(CH, MUM, "start again")], [not_available])
    conv.handle(CH, MUM, "back")
    answer_until(conv, "done", reply="no")  # she cannot drink: an emergency
    conv.store.save_route(MUM, bot="paediatrics", menu_open=False, finished=True)
    check("the emergency family that can't get there is still helped",
          [r.text for r in conv.handle(CH, MUM, "I can't get there")], [conv.engine.rules["cannot_attend"]["pink"]])  # fmt: skip
    check("no new check", [r.text for r in conv.handle(CH, MUM, "she has a fever")], [not_available])
