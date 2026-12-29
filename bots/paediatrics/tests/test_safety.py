"""Safety: behaviours that must never break, whatever else changes.

- An emergency message is answered in every state a family can be in.
- An answer the parent cannot give never makes the result less urgent.
- "Not sure" about a main symptom still asks that symptom's questions.
- An unsure danger sign is an emergency; unsure stridor is never home care.
- A baby under 2 months is never assessed."""

import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from helpers import Chat, OnWhatsApp, paediatric_case

from shalamar import access as acc
from shalamar import staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import SEVERITY, Engine
from shalamar_paediatrics.rules.questions import needed_questions
from shalamar_paediatrics.store import SQLiteStore

ENGINE = Engine()
CASES = yaml.safe_load((Path(__file__).parent / "data" / "vignettes.yaml").read_text(encoding="utf-8"))
CH = "whatsapp"
DANGER = ["unable_to_drink", "vomits_everything", "convulsions", "lethargic_or_unconscious"]


def _family(store, phone, *, code=False, consent="agreed", child=True):
    """A family in a given state."""
    store.enrol(phone, "MR-" + phone[-4:], "", acc.otp_expiry(), programmes={"paediatrics"})
    if not code:
        store.grant_access(phone)
    if consent:
        store.set_consent(phone, "paediatrics", consent)
        if consent == "agreed":
            store.set_study(phone, "paediatrics", True)
    if child:
        dob = (date.today() - timedelta(days=900)).isoformat()
        kid = store.register_child(store.household_for(CH, phone), "Ali", dob=dob)
        # A child's own code (there is no family code): still waiting, or already sent.
        store.set_child_code(kid.id, acc.hash_code(phone, kid.id, "123456"), acc.otp_expiry(), phone=phone)
        if not code:
            store.accept_child_code(kid.id)


def _states():
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "safety.db")
    conv = Chat(Conversation(ENGINE, store, require_enrolment=True))
    n = iter(range(100))

    def phone():
        return f"9230077{next(n):05d}"

    states = {}
    # A number without access is not here: until its code is accepted (or once staff switch it
    # off) it gets only the sign-up reply, even for an emergency (below).
    p = phone()
    _family(store, p, consent=None)
    states["not yet agreed"] = p
    p = phone()
    _family(store, p, consent="declined")
    states["did not agree"] = p
    p = phone()
    _family(store, p)
    conv.greeting(CH, p)
    conv.handle(CH, p, "yes")
    conv.handle(CH, p, "cough")
    states["in the middle of a check"] = p
    p = phone()
    _family(store, p)
    conv.greeting(CH, p)
    conv.handle(CH, p, "yes")
    conv.handle(CH, p, "cough")
    aid = store.get_conversation(CH, p)["assessment_id"]
    assert staff_actions.stop(store, *paediatric_case(store, aid), None, by="test").get("ok"), "could not stop"
    stopped = p
    p = phone()
    _family(store, p)
    store.save_conversation(CH, p, stage="checkin", pending="checkin:none")
    states["answering a check-in"] = p
    without = {}
    p = phone()
    _family(store, p, code=True, consent=None)
    without["waiting for the code"] = p
    p = phone()
    _family(store, p)
    store.set_enabled(p, False)
    without["switched off by staff"] = p
    without["stopped by staff"] = stopped
    return conv, states, without


CONV, STATES, WITHOUT_ACCESS = _states()


@pytest.mark.parametrize("message", ["my child is not breathing", "she is having a fit", "EMERGENCY"])
@pytest.mark.parametrize("state", list(STATES))
def test_emergency_is_answered_in_every_state(state, message):
    replies = CONV.handle(CH, STATES[state], message)
    assert any(r.kind == "result" and r.data.get("emergency") for r in replies), f"{state}: {replies}"


@pytest.mark.parametrize("message", ["my child is not breathing", "she is having a fit", "EMERGENCY"])
@pytest.mark.parametrize("state", list(WITHOUT_ACCESS))
def test_without_access_only_the_standard_reply(state, message):
    """Every message gets only the standard reply, an emergency's included:
    "Please send your Shalamar code" while the number waits for its code, the not-registered lines once
    staff have switched it off, "not available" and 1122 while the chatbot is stopped for the family."""
    replies = OnWhatsApp(CONV.conv).handle(CH, WITHOUT_ACCESS[state], message)
    assert not any(r.kind == "result" for r in replies), f"{state}: {replies}"
    said = " ".join(r.text or "" for r in replies)
    want = {"waiting for the code": "Please send your Shalamar code", "stopped by staff": "call 1122"}.get(
        state, "registered for it"
    )
    assert want in said, f"{state}: {replies}"


@pytest.mark.parametrize("message", ["my child is not breathing", "she is having a fit", "EMERGENCY"])
def test_an_unregistered_number_gets_only_the_register_reply(message):
    replies = CONV.handle(CH, "923009999999", message)
    assert not any(r.kind == "result" for r in replies), replies
    assert "registered" in " ".join(r.text or "" for r in replies), replies


def _rank(colour):
    return SEVERITY.index(colour)  # lower index = more urgent


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_not_sure_never_makes_it_less_urgent(case):
    """Each "no" in turn becomes "not sure": the result may only stay or become more urgent."""
    base = ENGINE.classify(case["facts"]).colour
    for sign, value in case["facts"].items():
        if value is False:
            unsure = dict(case["facts"], **{sign: None})
            got = ENGINE.classify(unsure).colour
            assert _rank(got) <= _rank(base), f"not sure about {sign}: {base} -> {got}"


@pytest.mark.parametrize("sign", DANGER)
def test_unsure_danger_sign_is_an_emergency(sign):
    facts = dict.fromkeys(DANGER, False) | {"age_months": 24, sign: None}
    assert ENGINE.classify(facts).colour == "pink"


def test_unsure_stridor_is_never_home_care():
    facts = dict.fromkeys(DANGER, False) | {
        "age_months": 24,
        "cough_or_difficult_breathing": True,
        "cough_duration_days": 2,
        "breaths_per_minute": 30,
        "chest_indrawing": False,
        "stridor": None,
        "recurrent_wheeze": False,
        "oedema_both_feet": False,
        "palms_pale": False,
    }
    assert ENGINE.classify(facts).colour != "green"


@pytest.mark.parametrize("symptom", ["diarrhoea", "fever", "cough_or_difficult_breathing", "ear_problem"])
def test_not_sure_about_a_symptom_still_asks_its_questions(symptom):
    """The parent says "not sure" to the symptom and "no" to everything else: the questions
    about that symptom are still asked, never skipped."""
    facts = dict.fromkeys(DANGER, False) | {"age_months": 24, symptom: None}
    gated = {m["id"] for m in ENGINE.modules if m.get("gated_by") == symptom}
    asked = []
    for _ in range(80):
        step = next(needed_questions(ENGINE, facts), None)
        if step is None:
            break
        module, sign = step
        asked.append(module)
        facts[sign] = 2 if ENGINE.signs[sign]["type"] == "number" else False
    assert gated & set(asked), f"not sure about {symptom}: none of its questions were asked"


def test_baby_under_2_months_is_never_assessed():
    result = ENGINE.classify({"age_months": 1})
    assert result.colour == "pink" and any(f.name == "YOUNG_INFANT_OUT_OF_SCOPE" for f in result.findings)


def test_tests_never_read_the_real_settings():
    """.env holds the real WhatsApp token: under the tests it is never read, so no test can
    send a real message or touch the real database."""
    from shalamar import envfile

    assert envfile._testing()


# A main symptom the parent names in their first message is taken at once,
# so they are not asked "does your child have a cough?" after saying so. A denial is not.
NAMED = {
    "she has cough since 3 days and fever, eating less": {"cough_or_difficult_breathing", "fever"},
    "no cough but fever": {"fever"},
    "fever and no cough": {"fever"},
    "not eating, no cough, has fever": {"fever"},
    "ear pain since 2 days": {"ear_problem"},
    "no fever, no diarrhoea": set(),
    "she doesnt have a cough": set(),
    "5 years old, not coughing": set(),
    "no loose motions": set(),
    "hi": set(),
}


@pytest.mark.parametrize("message", list(NAMED))
def test_named_symptom_is_not_asked_again(message):
    from shalamar_paediatrics.reading.symptoms import said_symptoms
    from shalamar_paediatrics.rules.engine import Engine

    assert set(said_symptoms(Engine(), message)) == NAMED[message]
