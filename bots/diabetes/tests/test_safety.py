"""G2 scope boundary, G3 output guard, G4 uncertainty policy isolation."""

import inspect

import pytest

from triage_bot.questions.definitions import QUESTIONS
from triage_bot.responses import templates as T
from triage_bot.safety import uncertainty
from triage_bot.safety.global_rules import detect_dose_request
from triage_bot.safety.output_guard import guard, scan

from conftest import Chat


@pytest.mark.parametrize("text", [
    "how much insulin should I take?",
    "should I increase my insulin?",
    "what's my correction dose",
    "how many units of novorapid for 300",
    "insulin kitni leni chahiye",
    "can I skip my lantus tonight",
    "what sliding scale should I use",
    "should I stop my metformin",
    "can I start my mother's diabetes tablets",
    "how much glimepiride should I take",
    "what is my insulin to carb ratio",
    "can I take extra insulin",
    "should I double my gliclazide",
])
def test_dose_requests_detected(text):
    assert detect_dose_request(text)


@pytest.mark.parametrize("text", ["I'm shaking", "I take insulin and feel sweaty", "I can't swallow", "",
                                  "I feel more tired and I take metformin", "my sugar is 400"])
def test_non_dose_messages_not_flagged(text):
    assert not detect_dose_request(text)


def test_dose_request_gets_scope_message_not_a_tier():
    c = Chat()
    r = c.say("How much insulin should I take?")
    t = "\n".join(r["messages"])
    assert "can't help with medicine doses" in t
    assert "Please discuss dose changes with your doctor" in t
    assert "do not stop your insulin when you are ill - contact your doctor about the dose" in t.lower()
    assert c.decision is None  # no triage decision made from the scope boundary
    assert c.qid == "safety_gate"  # triage continues
    assert c.session.audit[-1]["scope_boundary"] == "medicine_dose_refused"


def test_dose_request_does_not_block_emergency_detection():
    c = Chat()
    c.say("he passed out, how much insulin should I give him?")
    assert c.tier == 4


@pytest.mark.parametrize("text,category", [
    ("You have diabetes.", "diagnosis"),
    ("You have DKA.", "diagnosis"),
    ("you have HHS", "diagnosis"),
    ("You are hypoglycemic.", "diagnosis"),
    ("This is DKA.", "diagnosis"),
    ("This looks like DKA.", "diagnosis"),
    ("It sounds like a hypo.", "diagnosis"),
    ("These are signs of DKA.", "diagnosis"),
    ("You have an infection in your foot.", "diagnosis"),
    ("Probable diabetes.", "diagnosis"),
    ("Take 4 units now.", "medicine_dosing"),
    ("Increase your insulin tonight.", "medicine_dosing"),
    ("Stop your metformin.", "medicine_dosing"),
    ("Take 500 mg of metformin", "medicine_dosing"),
    ("Your insulin to carb ratio is 1:10", "medicine_dosing"),
    ("Rule B2 fired", "internal"),
    ("Rule B3-SAMEDAY fired", "internal"),
    ("You are Tier 3", "internal"),
    ("This is tier 2-urgent", "internal"),
    ("vomiting = TRUE", "internal"),
    ("status: PENDING", "internal"),
])
def test_output_guard_blocks(text, category):
    g = guard(text, "SAFE")
    assert g.replaced and g.text == "SAFE"
    assert category in {v["category"] for v in g.violations}


@pytest.mark.parametrize("text", [
    "Your symptoms may require urgent medical attention.",
    "These symptoms can sometimes occur during a diabetes-related emergency.",
    "Your symptoms warrant a diabetes test.",
    "These symptoms can be serious and need action.",
    "Take 15 g of fast-acting sugar: 3-4 teaspoons of sugar in half a glass of water.",
    "Once it is above 70 mg/dL, eat a snack.",
    "Your reading: 420 mg/dL.",
    "Urine strip: 2+ or more",
    "Blood ketones: 3.0 or more",
    "Do not stop your insulin when you are ill - contact your doctor about the dose.",
    "This may already be a diabetes emergency, not just diabetes starting.",
])
def test_output_guard_allows_triage_wording(text):
    assert not guard(text, "SAFE").replaced


def _all_template_strings():
    from conftest import HI, LO, make_state, mg
    from triage_bot.responses.renderer import rule_block
    from triage_bot.rules.definitions import RULES
    from triage_bot.rules.tiers import EMERGENCY
    out = [v for v in vars(T).values() if isinstance(v, str) and not v.startswith("All patient-facing")]
    out += [*T.INTRO] + list(T.SAFE_FALLBACK.values()) + list(T.EMERGENCY_FRAMING.values())
    out += [q.lead_in for q in QUESTIONS if q.lead_in]
    out += [T.safety_net(list(T.NET))]
    states = [make_state(), make_state(glucose="none"), make_state(glucose=mg(48)), make_state(glucose=mg(250)),
              make_state(glucose=mg(350)), make_state(glucose=mg(420)), make_state(glucose=HI),
              make_state(glucose=LO),
              make_state(glucose=mg(62), hypo_treated_3x_still_low=True, hypo_symptoms_worsening=True,
                         recurrent_hypos=True, hypos_2plus_this_week=True, severe_past_hypo=True, night_hypos=True,
                         does_not_notice_hypos=True, takes_insulin=True, takes_sulfonylurea=True, takes_sglt2=True,
                         missed_meal=True, weight_loss=True, thirst=True)]
    for r in RULES:
        for st in states:
            if r.tier == EMERGENCY:
                out.append(T.emergency_text(r.id, [r.id]))
            else:
                out += [rule_block(r.id, st), rule_block(r.id, st, True)]
    for st in states:
        out.append(T.interim_hypo(st))
        if st.glucose:
            out.append(T.reading_ack(st))
    for q in QUESTIONS:
        out += [q.text, q.clarify_text] + [o.label for o in q.options]
    return out


def test_every_patient_facing_string_passes_the_guard():
    for s in _all_template_strings():
        assert scan(s) == [], s


def test_g4_policy_is_isolated_in_one_module():
    src = inspect.getsource(uncertainty)
    assert "default_to_higher_tier" in src
    assert uncertainty.POLICY_NAME == "default_to_higher_tier"
    # the rule definitions do not contain uncertainty handling
    from triage_bot.rules import definitions
    assert "uncertain" not in inspect.getsource(definitions).lower().replace("uncertainty", "")


def test_guard_replacement_is_audited(monkeypatch):
    monkeypatch.setitem(T.CARDS, "B1", T.Card("You have diabetes. Rule B1.", 5))
    c = Chat()
    c.say("I'm very thirsty")
    for a in (["yes"], ["none"], ["none"], ["yes"], ["no"], ["none"], ["type2"]):
        c.pick(*a)
    assert c.tier == 2
    last = c.session.audit[-1]
    assert last["guard_violations"]
    assert "You have diabetes" not in "\n".join(c.last["messages"])
    assert T.SAFE_FALLBACK[2] in c.last["messages"]
