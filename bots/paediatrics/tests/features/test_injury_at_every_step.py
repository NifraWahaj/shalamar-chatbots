"""An injury, burn, bite, poisoning or swallowed object, written at any step: an emergency at once. Ordinary
phrases that only look like one are not (rulebook, `injury`).

    uv run pytest bots/paediatrics/tests/features/test_injury_at_every_step.py
"""

from datetime import UTC, datetime, timedelta

import pytest
from helpers import e
from test_emergency_while_code_waits import _emergency, family  # noqa: F401 - the fixture

from shalamar_paediatrics import child_codes
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH, PHONE = "whatsapp", "923000007020"
# What is said to reach each step, once the family has a child on record.
STEPS = {
    "nothing said yet": [],
    "which child": ["hi"],
    "what is wrong": ["hi", "yes"],
    "the harm question": ["hi", "yes", "my child is unwell"],
    "the questions": ["hi", "yes", "he has fever"],
}


@pytest.fixture
def conv(tmp_path):
    c = Conversation(e, SQLiteStore(tmp_path / "i.db"), require_enrolment=False)
    c.store.register_child(c.store.household_for(CH, PHONE), "Sana", dob="2023-01-01")
    return c


def at(conv, step: str) -> None:
    for text in STEPS[step]:
        conv.handle(CH, PHONE, text)


def urgent(replies) -> bool:
    return any(r.kind == "result" and r.data.get("emergency") for r in replies)


def raised(conv) -> list[str]:
    return [a["title"] for a in conv.store.alerts() if a["kind"] == "emergency"]


def test_the_steps_are_the_ones_meant(check, conv):
    at(conv, "the harm question")
    check("harm", conv.store.get_conversation(CH, PHONE)["stage"], "harm_check")
    conv.store.clear_conversation(CH, PHONE)
    at(conv, "the questions")
    check("asking", conv.store.get_conversation(CH, PHONE)["stage"], "asking")


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize(
    "said",
    [
        "she fell off the bed",
        "he drank kerosene",
        "swallowed a coin",
        "she hit her head",
        "seerhiyon se gir gaya",
        "ہاتھ جل گیا",
    ],
)
def test_an_injury_at_any_step_is_an_emergency(check, conv, step, said):
    at(conv, step)
    before = conv.store.get_conversation(CH, PHONE)
    out = conv.handle(CH, PHONE, said)
    check("an emergency", urgent(out), True)
    check("no questions", any(r.kind in ("question", "choice") for r in out), False)
    check("staff alerted once", len(raised(conv)), 1)
    check("nothing left open", conv.store.get_conversation(CH, PHONE), None)
    if aid := (before or {}).get("assessment_id"):
        check("the check is closed", conv.store.assessment_active(aid), False)
        check("their words are kept for staff", said in conv.store.parent_words(aid), True)


@pytest.mark.parametrize("step", ["the harm question", "the questions"])
@pytest.mark.parametrize(
    "said",
    [
        "she fell asleep",
        "fever fell last night",
        "a mosquito bite",
        "the thermometer is broken",
        "bukhar gir gaya",
        "munh mein zakhm hai",
        "مچھر نے کاٹ لیا",
        "no injury",
    ],
)
def test_a_phrase_that_only_looks_like_one_is_not(check, conv, step, said):
    at(conv, step)
    check(f"{said!r}", (urgent(conv.handle(CH, PHONE, said)), raised(conv)), (False, []))


def test_an_ordinary_phrase_does_not_hide_an_injury(check, conv):
    at(conv, "the questions")
    check("the rest is read", urgent(conv.handle(CH, PHONE, "she fell asleep then fell off the bed")), True)


def test_answers_about_drinking_are_not_poisoning(check, conv):
    at(conv, "the questions")
    check("while asked", urgent(conv.handle(CH, PHONE, "yes he drank something")), False)
    conv.store.clear_conversation(CH, PHONE)
    at(conv, "which child")
    check("before the questions it may be", urgent(conv.handle(CH, PHONE, "he drank something")), True)


@pytest.mark.parametrize(
    ("said", "is_one"),
    [
        ("no, he did not drink kerosene", False),
        ("no chot", False),
        ("nahi, zehar nahi", False),
        ("نہیں، زہر نہیں", False),
        ("he drank kerosene", True),
        ("no, but he drank kerosene", True),
        ("no she fell off the bed", True),
    ],
)
def test_a_no_to_the_harm_question(check, conv, said, is_one):
    at(conv, "the harm question")
    check(f"{said!r}", urgent(conv.handle(CH, PHONE, said)), is_one)


def test_a_finished_check_keeps_its_result(check, conv):
    at(conv, "the questions")
    aid = conv.store.get_conversation(CH, PHONE)["assessment_id"]
    result = e.classify({"fever": True, "age_months": 24})
    conv.store.complete_assessment(aid, result, e.version)
    conv.store.save_conversation(CH, PHONE, stage="done", pending=None)
    check("a new emergency", urgent(conv.handle(CH, PHONE, "now she fell off the bed")), True)
    check("the earlier result stays", conv.store.outcome_before(aid), result.colour)
    check("staff alerted", len(raised(conv)), 1)


def test_during_sign_up(check, family):  # noqa: F811
    """After the code, while the language or the consent is asked. Their words are not kept yet."""
    conv, _router, say, _sign_up, _reissue, alerts = family
    store, phone = conv.store, "923000007001"
    store.enrol(phone, "MR-1", "", (datetime.now(UTC) + timedelta(hours=1)).isoformat(), programmes={"paediatrics"})
    kid = store.register_child(store.household_for("whatsapp", phone), "Ayesha", dob="2024-01-01")
    code = child_codes.issue(store, phone, kid.id, "test")
    check("before the code: only the code reply", _emergency(say("she fell off the bed")), False)
    say(code)
    check("at the language", _emergency(say("she fell off the bed")), True)
    say("English")
    check("at the consent", _emergency(say("he swallowed a coin")), True)
    check("alerted", "emergency" in alerts(), True)
    kept = [r["detail"] for r in store.platform.db.execute("SELECT detail FROM audit WHERE action='injury_emergency'")]
    check("their words are not kept", any("bed" in d or "coin" in d for d in kept), False)


def test_a_doctor_reads_it_during_a_chat(check, family):  # noqa: F811
    conv, _router, say, sign_up, _reissue, alerts = family
    sign_up()
    until = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    conv.store.platform.set_doctor("whatsapp", "923000007001", "dr", until)
    before = alerts().count("emergency")
    check("kept for the doctor", _emergency(say("she fell off the bed")), False)
    check("no emergency alert", alerts().count("emergency"), before)
