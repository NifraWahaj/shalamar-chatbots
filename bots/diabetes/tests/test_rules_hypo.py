"""Scenario A, Hypoglycaemia (approved rules A1, A2, A3; Revision 2)."""

import pytest

from triage_bot.rules.tiers import EMERGENCY, HOME, URGENT

from conftest import LO, baseline, mg, statuses, triage

HISTORY_NONE = dict(recurrent_hypos=False, hypos_2plus_this_week=False, severe_past_hypo=False,
                    night_hypos=False, does_not_notice_hypos=False, recent_reading_below_54=False,
                    hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False)


def hypo(**kw):
    return baseline(**{"shaking": True, "sweating": True, **HISTORY_NONE, **kw})


# --- A1: home treatment ----------------------------------------------------------

def test_a1_symptoms_and_reading_below_70_is_home_treatment():
    out = triage(glucose=62, **hypo())
    assert out.tier == HOME and out.primary_rule == "A1"


def test_a1_without_a_glucometer_treats_on_symptoms():
    out = triage(glucose="none", **hypo())
    assert out.tier == HOME and out.primary_rule == "A1"


def test_a1_reading_below_70_counts_even_with_no_symptoms():
    out = triage(glucose=65, **baseline(**HISTORY_NONE))
    assert "A1" in out.triggered and out.tier == HOME


def test_hypo_symptoms_with_a_normal_reading_are_not_treated_as_a_low():
    s = statuses(glucose=120, **hypo())
    assert s["A1"] in ("NOT_TRIGGERED", "NOT_APPLICABLE") and s["A1-U"] in ("NOT_TRIGGERED", "NOT_APPLICABLE")


def test_a1_needs_the_gate_question_answered():
    s = statuses(glucose=62, shaking=True)
    assert s["A1"] == "PENDING"


def test_a1_gate_no_is_emergency_never_home():
    out = triage(glucose=62, **hypo(awake_answering_swallowing=False))
    assert out.tier == EMERGENCY and out.primary_rule == "A3"


# --- A1 escalation -> Tier 2-URGENT ------------------------------------------------

@pytest.mark.parametrize("glucose,extra", [
    (50, {}),                                     # Level 2: < 54 mg/dL
    (LO, {}),                                     # meter LO
    (62, dict(hypo_treated_3x_still_low=True)),  # still < 70 after 3 cycles
    (62, dict(hypo_symptoms_worsening=True)),    # worsening
    ("none", dict(hypo_symptoms_worsening=True)),
])
def test_a1_escalates_to_urgent_doctor_review(glucose, extra):
    out = triage(glucose=glucose, **hypo(**extra))
    assert out.tier == URGENT and out.primary_rule == "A1-U"
    assert "A1" in out.triggered and "A1" not in out.reported  # the band supersedes plain A1


def test_reading_of_54_is_level1_not_level2():
    out = triage(glucose=54, **hypo())
    assert out.primary_rule == "A1" and out.tier == HOME


# --- A2: recurrent / severe / night / unaware -> Tier 2-URGENT ----------------------

@pytest.mark.parametrize("feature", ["recurrent_hypos", "severe_past_hypo", "night_hypos", "does_not_notice_hypos"])
def test_a2_features_are_urgent_within_a_week(feature):
    out = triage(glucose=62, **hypo(**{feature: True}))
    assert out.current_tier == URGENT and "A2" in out.reported


def test_a2_two_or_more_episodes_a_week_is_24_48h():
    out = triage(glucose=62, **hypo(recurrent_hypos=True, hypos_2plus_this_week=True))
    assert "A2-48H" in out.reported and "A2" not in out.reported


@pytest.mark.parametrize("extra,glucose", [(dict(recent_reading_below_54=True), 62), ({}, 50)])
def test_a2_with_a_reading_below_54_is_24_48h(extra, glucose):
    out = triage(glucose=glucose, **hypo(night_hypos=True, **extra))
    assert "A2-48H" in out.triggered


def test_a2_collects_medicines_and_missed_meals_before_deciding():
    out = triage(glucose=62, **hypo(night_hypos=True))
    assert out.kind == "question" and out.selection.purpose == "collect"
    assert out.selection.question.id in ("medicines", "missed_meal")


def test_a2_decides_once_collected_and_never_changes_tier():
    out = triage(glucose=62, **hypo(night_hypos=True, takes_insulin=True, takes_sulfonylurea=False,
                                    takes_sglt2=False, takes_other_diabetes_medicine=False, missed_meal=True))
    assert out.kind == "decision" and out.tier == URGENT


# --- A3 --------------------------------------------------------------------------

@pytest.mark.parametrize("feature", [dict(unconscious=True), dict(seizure=True), dict(unable_to_swallow=True),
                                     dict(responding_normally=False)])
def test_a3_features_with_hypo_symptoms_are_emergency(feature):
    out = triage(**{**hypo(), **feature})
    assert out.tier == EMERGENCY and out.primary_rule == "A3"


def test_a3_by_reading_alone():
    out = triage(glucose=mg(40), unconscious=True)
    assert out.primary_rule == "A3"
