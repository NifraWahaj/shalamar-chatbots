"""Scenario B, DKA and severe hyperglycaemia (approved rules B1, B2, B3; Revision 2)."""

import pytest

from triage_bot.rules.tiers import EMERGENCY, ROUTINE, URGENT

from conftest import HI, baseline, statuses, triage

T2_NO_SGLT2 = dict(type_1_diabetes=False, takes_sglt2=False)


# --- B1: symptoms, no meter reading ---------------------------------------------

def test_b1_symptoms_without_a_reading_is_routine_within_a_week():
    out = triage(glucose="none", **baseline(thirst=True, **T2_NO_SGLT2))
    assert out.tier == ROUTINE and out.primary_rule == "B1"


def test_b1_also_used_for_a_reading_below_250():
    out = triage(glucose=180, **baseline(thirst=True, **T2_NO_SGLT2))
    assert out.primary_rule == "B1"


def test_b1_needs_a_diagnosis():
    s = statuses(glucose="none", **baseline(thirst=True, has_diabetes_diagnosis=False))
    assert s["B1"] == "NOT_TRIGGERED" and s["C1"] == "PENDING"


# --- B3: reading bands --------------------------------------------------------

@pytest.mark.parametrize("value,rule,tier", [
    (250, "B3-ROUTINE", ROUTINE), (300, "B3-ROUTINE", ROUTINE),
    (301, "B3-24H", URGENT), (399, "B3-24H", URGENT),
    (400, "B3-SAMEDAY", URGENT), (580, "B3-SAMEDAY", URGENT),
])
def test_b3_bands(value, rule, tier):
    # unwell with glucose above 250: the ketone question is due, answered "not high"
    out = triage(glucose=value, **baseline(thirst=True, known_high_ketones=False, **T2_NO_SGLT2))
    assert out.primary_rule == rule and out.tier == tier


def test_meter_hi_is_same_day():
    out = triage(glucose=HI, **baseline(**T2_NO_SGLT2))
    assert out.primary_rule == "B3-SAMEDAY"


def test_concerning_reading_without_any_symptom_is_not_dismissed():
    # the example in the brief: 400 mg/dL with no hyperglycaemia symptoms
    out = triage(glucose=400, **baseline(**T2_NO_SGLT2))
    assert out.kind == "decision" and out.tier == URGENT and out.primary_rule == "B3-SAMEDAY"


def test_reading_alone_with_250_is_routine_review():
    out = triage(glucose=260, **baseline(**T2_NO_SGLT2))
    assert out.primary_rule == "B3-ROUTINE"


# --- B2 ---------------------------------------------------------------------------

@pytest.mark.parametrize("feature", ["vomiting", "abdominal_pain", "breathing_changes", "fruity_breath",
                                     "unable_to_drink"])
def test_b2_features_are_emergency_at_any_reading(feature):
    for glucose in (120, 450, "none"):
        out = triage(glucose=glucose, **baseline(**{feature: True}))
        assert out.tier == EMERGENCY and out.primary_rule == "B2", (feature, glucose)


def test_b2_does_not_need_a_high_reading_euglycaemic_dka():
    # SGLT2 user, near-normal glucose, high urine ketones
    out = triage(glucose=150, **baseline(fatigue=True, type_1_diabetes=False, takes_sglt2=True,
                                         known_high_ketones=True))
    assert out.tier == EMERGENCY and out.primary_rule == "B2"


def test_drowsiness_with_a_high_reading_is_b2():
    out = triage(glucose=320, **baseline(confused_or_drowsy=True))
    assert out.primary_rule == "B2"


def test_confusion_with_a_low_reading_is_not_b2():
    s = statuses(glucose=50, **baseline(confused_or_drowsy=True))
    assert s["B2"] == "NOT_TRIGGERED" and s["A1-U"] == "TRIGGERED"


def test_undiagnosed_person_with_confusion_is_b2():
    out = triage(glucose="none", **baseline(has_diabetes_diagnosis=False, confused_or_drowsy=True))
    assert out.primary_rule in ("B2", "C2") and out.tier == EMERGENCY


# --- ketones: asked only where the clinician said ----------------------------------

def _ketone_pending(**kw):
    return "known_high_ketones" in triage(**kw).results["B2"].missing


def test_ketones_asked_in_type1_with_symptoms():
    assert _ketone_pending(glucose=180, **baseline(thirst=True, type_1_diabetes=True))


def test_ketones_asked_for_sglt2_users_with_symptoms():
    assert _ketone_pending(glucose=180, **baseline(thirst=True, type_1_diabetes=False, takes_sglt2=True))


def test_ketones_asked_when_unwell_and_above_250():
    assert _ketone_pending(glucose=300, **baseline(thirst=True, **T2_NO_SGLT2))


def test_ketones_not_asked_type2_no_sglt2_below_250():
    s = statuses(glucose=180, **baseline(thirst=True, **T2_NO_SGLT2))
    assert s["B2"] == "NOT_TRIGGERED"


def test_ketones_not_asked_when_well_at_300_type2():
    s = statuses(glucose=300, **baseline(**T2_NO_SGLT2))
    assert s["B2"] == "NOT_TRIGGERED"


def test_volunteered_high_ketones_always_count():
    out = triage(glucose=150, **baseline(**T2_NO_SGLT2, known_high_ketones=True))
    assert out.primary_rule == "B2"


@pytest.mark.parametrize("option,high", [("urine_high", True), ("urine_low", False), ("blood_high", True),
                                         ("blood_low", False), ("not_checked", False)])
def test_ketone_options_follow_the_approved_thresholds(option, high):
    from triage_bot.questions.definitions import QUESTIONS_BY_ID
    sets = dict(QUESTIONS_BY_ID["ketones"].option(option).sets)
    assert sets["known_high_ketones"] == ("true" if high else "false")
    label = QUESTIONS_BY_ID["ketones"].option(option).label
    if option == "urine_high":
        assert "2+" in label
    if option == "blood_high":
        assert "3.0" in label
