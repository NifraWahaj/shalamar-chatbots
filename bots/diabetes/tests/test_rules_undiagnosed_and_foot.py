"""Scenario C (possible undiagnosed diabetes) and scenario D (foot); approved Revision 2."""

import pytest

from triage_bot.rules.tiers import EMERGENCY, HOME, ROUTINE, URGENT

from conftest import baseline, statuses, triage

UNDIAGNOSED = dict(has_diabetes_diagnosis=False, weight_loss=False, slow_healing_sores=False,
                   rapid_worsening=False, diarrhoea=False)


def undiag(**kw):
    return baseline(**{**UNDIAGNOSED, **kw})


# --- C1 / C2 ------------------------------------------------------------------

def test_c1_baseline_is_test_within_a_week():
    out = triage(glucose="none", **undiag(thirst=True))
    assert out.primary_rule == "C1" and out.tier == ROUTINE


def test_c1_reading_200_299_is_few_days():
    out = triage(glucose=230, **undiag(thirst=True))
    assert out.primary_rule == "C1-FEWDAYS" and "C1" not in out.reported


@pytest.mark.parametrize("glucose", [300, 350, 480])
def test_c1_family_meter_300_or_more_is_urgent_24h(glucose):
    # unwell with glucose above 250: ketones are asked (approved B1/B3 action), answered "not high"
    out = triage(glucose=glucose, **undiag(thirst=True, known_high_ketones=False))
    assert out.primary_rule == "C1-U" and out.tier == URGENT


def test_c1_marked_weight_loss_with_thirst_is_urgent():
    out = triage(glucose="none", **undiag(thirst=True, weight_loss=True))
    assert out.primary_rule == "C1-U"


def test_c1_weight_loss_alone_is_routine():
    out = triage(glucose="none", **undiag(weight_loss=True))
    assert out.primary_rule == "C1"


def test_reading_alone_in_undiagnosed_person_is_not_dismissed():
    out = triage(glucose=320, **undiag())
    assert out.primary_rule == "C1-U"


@pytest.mark.parametrize("flag", ["rapid_worsening", "diarrhoea", "abdominal_pain", "breathing_changes",
                                  "vomiting"])
def test_c2_red_flags_are_emergency(flag):
    out = triage(glucose="none", **undiag(thirst=True, **{flag: True}))
    assert out.tier == EMERGENCY


# --- D: foot ----------------------------------------------------------------------

FOOT_CLEAR = dict(foot_problem=True, foot_wound=False, foot_blister=False, foot_bleeding_callus=False,
                  foot_wound_not_healing_2wk=False, foot_redness=False, foot_swelling=False, foot_warmth=False,
                  foot_discharge=False, foot_odour=False, foot_redness_spreading=False, fever=False,
                  foot_colour_change=False, foot_temperature_difference=False, foot_black_or_blue=False,
                  foot_cold_pale_painful=False, foot_new_severe_pain_numb=False)


def foot(**kw):
    return baseline(**{**FOOT_CLEAR, **kw})


def test_d1_intact_skin_is_home_care():
    out = triage(glucose=130, **foot())
    assert out.primary_rule == "D1" and out.tier == HOME


@pytest.mark.parametrize("skin", ["foot_wound", "foot_blister", "foot_bleeding_callus"])
def test_d4_any_skin_break_is_urgent_24_48h_never_home(skin):
    out = triage(glucose=130, **foot(**{skin: True}))
    assert out.primary_rule == "D4" and out.tier == URGENT
    assert "D1" not in out.triggered


def test_wound_not_healing_after_2_weeks_is_48h():
    out = triage(glucose=130, **foot(foot_wound_not_healing_2wk=True))
    assert out.primary_rule == "D2-48H" and "D4" not in out.reported


@pytest.mark.parametrize("sign", ["foot_redness", "foot_swelling", "foot_warmth", "foot_discharge", "foot_odour"])
def test_d2_infection_signs_same_day(sign):
    out = triage(glucose=130, **foot(foot_wound=True, foot_crackling=False, foot_generally_unwell=False,
                                     glucose_suddenly_very_high=False, **{sign: True}))
    assert out.primary_rule == "D2-SAMEDAY" and out.tier == URGENT and "D4" not in out.triggered


@pytest.mark.parametrize("sign", ["foot_crackling", "foot_generally_unwell", "glucose_suddenly_very_high"])
def test_d2_escalates_to_tier3(sign):
    out = triage(glucose=130, **foot(foot_redness=True, **{sign: True}))
    assert out.tier == EMERGENCY and out.primary_rule == "D2-ESC"


@pytest.mark.parametrize("sign", ["foot_redness_spreading", "foot_colour_change", "foot_temperature_difference",
                                  "foot_black_or_blue", "foot_cold_pale_painful", "foot_new_severe_pain_numb",
                                  "fever"])
def test_d3_red_flags_are_emergency(sign):
    out = triage(glucose=130, **foot(**{sign: True}))
    assert out.tier == EMERGENCY and out.primary_rule == "D3"


def test_fever_without_a_foot_problem_is_not_d3():
    s = statuses(**baseline(fever=True))
    assert s["D3"] != "TRIGGERED"


def test_absence_of_pain_is_not_a_variable_that_could_lower_the_tier():
    # approved D1/D4: "absence of pain must never lower the tier" - so no rule reads a "no pain" input
    from triage_bot.state.variables import VARIABLES
    assert not any("no_pain" in v or "painless" in v or v == "foot_pain" for v in VARIABLES)
