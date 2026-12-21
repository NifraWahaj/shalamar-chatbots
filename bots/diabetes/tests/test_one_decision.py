"""Regression tests for the reported conversation (17 Nov 2026):

  1. "I don't know" my diabetes type was re-asked
  2. two conflicting outcomes were shown ("see a doctor urgently ... 48 hours"
     next to "see a doctor within 1 week")
  3. the flow must not depend on Type 1 vs Type 2 (Type 2 is the main population)
  5. "Why this decision?" must trace the decision to approved rule ids
"""

import itertools

import pytest

from triage_bot.responses import templates as T
from triage_bot.responses.renderer import decision_messages
from triage_bot.rules.definitions import RULES_BY_ID
from triage_bot.rules.tiers import EMERGENCY

from conftest import Chat, baseline, make_state, triage
from test_rules_undiagnosed_and_foot import FOOT_CLEAR

REPORTED = (["yes"], ["none"], ["sweating", "thirst", "frequent_urination"], ["yes"], ["no"])


def run_reported(type_answer="not_sure", meds=("none",)):
    c = Chat()
    c.say("")
    c.answer(*REPORTED)
    while c.qid:
        q = c.qid
        if q == "medicines":
            c.pick(*meds)
        elif q == "diabetes_type":
            c.pick(type_answer)
        elif q == "ketones":
            c.pick("not_checked")
        elif q == "hypo_frequency":
            c.pick("rare")
        else:
            c.pick("none")
    return c


# --- 1. unknown diabetes type ------------------------------------------------------------

def test_unknown_type_is_recorded_once_and_never_reasked():
    c = run_reported("not_sure")
    assert c.asked.count("diabetes_type") == 1
    assert c.session.state.get("type_1_diabetes").value == "unknown"
    assert "diabetes_type" in c.session.history.accepted_unknown
    assert not any("hard to answer" in m for rec in c.session.audit for m in rec["patient_messages"])


def test_unknown_type_is_handled_by_asking_ketones_directly():
    # the type only decides whether ketones need asking; if it is unknown the
    # ketone question is asked (safety-first), so no information is lost
    c = run_reported("not_sure")
    assert "ketones" in c.asked
    assert c.asked.index("diabetes_type") < c.asked.index("ketones")


def test_unknown_type_is_not_escalated_by_g4():
    c = run_reported("not_sure")
    assert c.decision["via"] == "rules" and not c.decision["needs_clinician_review"]


# --- 2. one patient, one decision --------------------------------------------------------

def test_the_reported_conversation_now_gives_one_decision():
    c = run_reported("not_sure")
    assert c.decision["tier"] == 2 and c.decision["decided_by"] == "B1" and c.decision["outranked"] == ["A1"]
    msgs = c.last["messages"]
    assert msgs[0].startswith("*See a doctor within 1 week.*")
    text = "\n".join(msgs)
    # A1 does not produce an outcome of its own ...
    assert "You can manage this at home" not in text
    assert not any(m.startswith("*See a doctor urgently") for m in msgs)
    # ... its first aid is kept as an action, and its urgent-review criterion is a conditional escalation
    assert "Keep following the low-sugar steps" in text
    sooner = [m for m in msgs if m.startswith(T.SOONER_HEAD)][0]
    assert "If the sugar is still below 70 mg/dL after 3 treatments" in sooner


def _heads(text):
    return {c.head for c in T.CARDS.values() if c.head in text}


COMBINATIONS = {
    "hypo + high-sugar symptoms (no meter)": dict(glucose="none", sweating=True, thirst=True,
                                                  type_1_diabetes=False, takes_sglt2=False),
    "hypo + infected foot": dict(glucose=62, sweating=True, **{**FOOT_CLEAR, "foot_redness": True}),
    "hypo + blister": dict(glucose=62, sweating=True, **{**FOOT_CLEAR, "foot_blister": True}),
    "LO + high-sugar symptoms": dict(glucose="LO", shaking=True, thirst=True),
    "night lows + thirst": dict(glucose="none", sweating=True, night_hypos=True, thirst=True,
                                type_1_diabetes=False, takes_sglt2=False),
    "420 + foot wound": dict(glucose=420, type_1_diabetes=False, takes_sglt2=False,
                             **{**FOOT_CLEAR, "foot_wound": True}),
    "260 + intact foot": dict(glucose=260, type_1_diabetes=False, takes_sglt2=False, **FOOT_CLEAR),
    "thirst 180 + foot wound not healing": dict(glucose=180, thirst=True, type_1_diabetes=False, takes_sglt2=False,
                                                **{**FOOT_CLEAR, "foot_wound_not_healing_2wk": True}),
    "undiagnosed 230 + intact foot": dict(glucose=230, has_diabetes_diagnosis=False, weight_loss=False,
                                          slow_healing_sores=False, **FOOT_CLEAR),
    "undiagnosed weight loss + blister": dict(glucose="none", has_diabetes_diagnosis=False, thirst=True,
                                              weight_loss=True, slow_healing_sores=False, rapid_worsening=False,
                                              diarrhoea=False, **{**FOOT_CLEAR, "foot_blister": True}),
}
HISTORY_CLEAR = dict(hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False, recurrent_hypos=False,
                     hypos_2plus_this_week=False, severe_past_hypo=False, does_not_notice_hypos=False,
                     recent_reading_below_54=False, takes_insulin=False, takes_sulfonylurea=False,
                     takes_other_diabetes_medicine=False, missed_meal=False, known_high_ketones=False,
                     foot_crackling=False, foot_generally_unwell=False, glucose_suddenly_very_high=False)


@pytest.mark.parametrize("name", COMBINATIONS)
def test_overlapping_rules_render_exactly_one_outcome(name):
    from conftest import LO
    kw = dict(COMBINATIONS[name])
    if kw.get("glucose") == "LO":
        kw["glucose"] = LO
    values = {**HISTORY_CLEAR, "night_hypos": False, **kw}
    glucose = values.pop("glucose")
    out = triage(glucose=glucose, **baseline(**values))
    assert out.kind == "decision" and out.tier < EMERGENCY, (name, out.kind, out.selection)
    assert len(out.reported) >= 2, (name, out.reported)  # it really is an overlap
    state = make_state(glucose=glucose, **baseline(**values))
    msgs = decision_messages(out, state)
    primary = T.CARDS[out.primary_rule]
    assert msgs[0].startswith(primary.head)
    # no other outcome headline anywhere in the reply
    assert _heads("\n".join(msgs)) == {primary.head}, name
    # every "get help sooner" item is more urgent than the decision
    for m in msgs:
        if m.startswith(T.SOONER_HEAD):
            for r in out.reported:
                for rank, text in T.CARDS[r].escalations:
                    if text in m:
                        assert rank < primary.rank
    # the decision is the highest level triggered
    assert RULES_BY_ID[out.primary_rule].tier == max(RULES_BY_ID[r].tier for r in out.triggered)


def test_same_level_rule_is_added_to_the_same_visit_not_a_second_timeframe():
    out = triage(glucose=420, **baseline(**{**HISTORY_CLEAR, "type_1_diabetes": False, "takes_sglt2": False,
                                            **FOOT_CLEAR, "foot_wound": True}))
    msgs = decision_messages(out, make_state(glucose=420, **baseline(**{**FOOT_CLEAR, "foot_wound": True})))
    assert out.primary_rule == "B3-SAMEDAY" and "D4" in out.reported
    assert "At the same visit, also get checked" in msgs[0] and "within 24-48 hours" not in msgs[0]


def test_audit_records_the_one_decision_and_what_it_outranked():
    c = run_reported("type2")
    d = c.decision
    assert d["decided_by"] == d["rule_id"] == "B1" and d["outranked"] == ["A1"] and d["same_level"] == []


# --- 3. Type 2 focus; Type 1 and unknown are assessed the same way -----------------------

@pytest.mark.parametrize("type_answer", ["type1", "type2", "not_sure"])
def test_every_type_gets_the_same_symptom_assessment(type_answer):
    c = run_reported(type_answer)
    assessed = [q for q in c.asked if q not in ("diabetes_type", "medicines", "ketones")]
    base = [q for q in run_reported("type2").asked if q not in ("diabetes_type", "medicines", "ketones")]
    assert assessed == base  # hypo escalation, hypo history ... asked regardless of type
    assert c.decision["tier"] == 2 and c.decision["rule_id"] == "B1"


def test_type_only_changes_whether_ketones_are_asked():
    assert "ketones" not in run_reported("type2").asked     # type 2, no SGLT2: approved rule says no ketone check
    assert "ketones" in run_reported("type1").asked
    assert "ketones" in run_reported("not_sure").asked
    assert "ketones" in run_reported("type2", meds=("takes_sglt2",)).asked  # SGLT2 users, whatever the type


def test_type2_is_offered_first():
    from triage_bot.questions.definitions import QUESTIONS_BY_ID
    assert [o.id for o in QUESTIONS_BY_ID["diabetes_type"].options][:2] == ["type2", "type1"]


def test_type_variable_is_read_by_no_rule_except_the_ketone_gate():
    users = [r.id for r in RULES_BY_ID.values() if "type_1_diabetes" in r.criteria.variables()]
    assert users == ["B2"]


@pytest.mark.parametrize("type_value", [True, False, None])
def test_type1_never_bypasses_foot_or_undiagnosed_or_hypo_rules(type_value):
    for kw, expected in ((dict(glucose=62, sweating=True, **HISTORY_CLEAR, night_hypos=False), "A1"),
                         (dict(glucose=130, **{**FOOT_CLEAR, "foot_blister": True}), "D4"),
                         (dict(glucose=180, thirst=True, takes_sglt2=False, known_high_ketones=False), "B1")):
        g = kw.pop("glucose")
        out = triage(glucose=g, **baseline(type_1_diabetes=type_value, **kw))
        assert expected in out.triggered, (type_value, expected, out.triggered)


# --- 5. "Why this decision?" ---------------------------------------------------------------

def test_rationale_traces_the_decision_to_approved_rule_ids():
    c = run_reported("type2")
    r = c.last["rationale"]
    assert c.last["decision_index"] == 0
    assert r["level"].startswith("Tier 2") and r["headline"] == "See a doctor within 1 week."
    decided = [x for x in r["rules"] if x["role"] == "decided"][0]
    assert decided["rule_id"] == "B1" and decided["link"] == "/rules#B1"
    assert "Isolated hyperglycaemia symptoms" in decided["approved_criteria"]
    assert "within 1 week" in decided["approved_decision"] and decided["approved_action"]
    whats = {e["what"] for e in decided["evidence"]["present"]}
    assert {"increased / extreme thirst", "urinating more than usual"} <= whats
    assert any("Which of these do you have" in e["from"] for e in decided["evidence"]["present"])
    outranked = [x for x in r["rules"] if x["role"] == "outranked"]
    assert [x["rule_id"] for x in outranked] == ["A1"]
    assert r["glucose"]["reading"].startswith("no reading")
    assert {x["rule_id"] for x in r["ruled_out_emergency"]} >= {"G1", "B2"}


def test_rationale_shows_the_glucose_reading_and_band():
    c = Chat()
    c.say("")
    c.answer(["yes"], ["none"], ["none"], ["yes"], ["yes"])
    c.say("400")
    c.answer(["takes_other_diabetes_medicine"], ["type2"])
    r = c.last["rationale"]
    assert r["glucose"]["reading"] == "400 mg/dL"
    x = [x for x in r["rules"] if x["role"] == "decided"][0]
    assert x["rule_id"] == "B3" and x["engine_rule"] == "B3-SAMEDAY" and x["link"] == "/rules#B3"
    assert any(e["what"] == "Blood glucose reading" and e["answer"] == "400 mg/dL" for e in x["evidence"]["present"])


def test_rationale_for_uncertainty_cites_g4():
    c = Chat()
    c.say("")
    c.answer(["not_sure"], ["not_sure"])
    r = c.last["rationale"]
    assert any(x["rule_id"] == "G4" and x["link"] == "/rules#G4" for x in r["rules"])
    assert "unclear" in r["why_level"]


def test_rationale_for_emergency():
    c = Chat()
    c.say("ammi behosh ho gayi hain")
    r = c.last["rationale"]
    assert r["rules"][0]["rule_id"] == "G1" and r["level"].startswith("Tier 3")
    assert any(e["from"] == "your typed message" for e in r["rules"][0]["evidence"]["present"])


def test_every_approved_rule_id_in_a_rationale_exists_in_the_reference():
    from triage_bot.rules.approved import load
    ids = {r["id"] for r in load()["rules"]}
    assert {RULES_BY_ID[r].source_rule for r in RULES_BY_ID} <= ids
    assert "G4" in ids
