"""Several scenarios at once: the highest tier wins, every scenario still gets its advice."""

from triage_bot.rules.tiers import EMERGENCY, HOME, ROUTINE, URGENT

from conftest import baseline, triage
from test_rules_undiagnosed_and_foot import FOOT_CLEAR

A1_READY = dict(shaking=True, hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False,
                recurrent_hypos=False, hypos_2plus_this_week=False, severe_past_hypo=False, night_hypos=False,
                does_not_notice_hypos=False, recent_reading_below_54=False)
T2 = dict(type_1_diabetes=False, takes_sglt2=False)


def test_a1_plus_infected_foot_is_urgent_same_day_with_hypo_guidance():
    out = triage(glucose=62, **baseline(**{**FOOT_CLEAR, **A1_READY, "foot_redness": True,
                                           "foot_crackling": False, "foot_generally_unwell": False,
                                           "glucose_suddenly_very_high": False}))
    assert out.tier == URGENT and out.primary_rule == "D2-SAMEDAY" and "A1" in out.reported


def test_a1_plus_b2_is_emergency():
    out = triage(glucose=62, **baseline(vomiting=True, **A1_READY))
    assert out.tier == EMERGENCY and {"B2", "A1"} <= set(out.triggered)


def test_a2_plus_b1_both_recorded_highest_wins():
    out = triage(glucose="none", **baseline(**{**A1_READY, "night_hypos": True, "thirst": True, **T2,
                                               "takes_insulin": True, "takes_sulfonylurea": False,
                                               "takes_other_diabetes_medicine": False, "missed_meal": False}))
    assert out.tier == URGENT and {"A2", "B1", "A1"} <= set(out.triggered)


def test_c1_plus_d3_is_emergency_from_the_foot():
    out = triage(glucose="none", **baseline(**{**FOOT_CLEAR, "has_diabetes_diagnosis": False, "thirst": True,
                                               "rapid_worsening": False, "diarrhoea": False,
                                               "foot_redness_spreading": True}))
    assert out.tier == EMERGENCY and out.primary_rule == "D3"


def test_a1_plus_d1_stays_home():
    out = triage(glucose=62, **baseline(**{**FOOT_CLEAR, **A1_READY}))
    assert out.tier == HOME and set(out.reported) == {"A1", "D1"}


def test_no_fixed_scenario_priority_foot_can_outrank_hypo():
    out = triage(glucose=62, **baseline(**{**FOOT_CLEAR, **A1_READY, "fever": True}))
    assert out.tier == EMERGENCY and out.primary_rule == "D3"


def test_b3_band_and_d4_both_urgent_both_reported():
    out = triage(glucose=420, **baseline(**{**FOOT_CLEAR, **T2, "foot_wound": True}))
    assert out.tier == URGENT and {"B3-SAMEDAY", "D4"} <= set(out.reported)
    assert out.primary_rule == "B3-SAMEDAY"  # same-day wording before 24-48 h


def test_c1_reading_band_and_b_rules_never_both_apply():
    # C is for people without a diagnosis, B for people with one
    out = triage(glucose=260, **baseline(**T2))
    assert out.primary_rule == "B3-ROUTINE" and not any(r.startswith("C") for r in out.triggered)
    out = triage(glucose=260, **baseline(has_diabetes_diagnosis=False, weight_loss=False, slow_healing_sores=False))
    assert out.primary_rule == "C1-FEWDAYS" and not any(r.startswith("B") for r in out.triggered)


def test_routine_symptom_rule_and_reading_band_combine():
    out = triage(glucose=180, **baseline(**{**T2, "thirst": True, **FOOT_CLEAR}))
    assert out.tier == ROUTINE and set(out.reported) == {"B1", "D1"}
