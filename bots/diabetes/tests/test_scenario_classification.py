"""Every scenario that applies ends up classified, and G4 (uncertainty) never lowers a result.

Regression for the old gap: once another scenario had reached a tier, the
engine stopped pursuing a scenario that was active but not yet classified, so
its guidance (e.g. hypo self-treatment) was never given. Revision 2 adds
readings, so a scenario can also be "possibly active" until the reading is
known; it is still pursued.
"""

from triage_bot.questions.selector import QuestionHistory
from triage_bot.rules.tiers import EMERGENCY, ROUTINE, URGENT

from conftest import baseline, triage
from test_rules_undiagnosed_and_foot import FOOT_CLEAR

SWOLLEN_FOOT = dict(FOOT_CLEAR, foot_swelling=True, foot_crackling=False, foot_generally_unwell=False,
                    glucose_suddenly_very_high=False)


def test_reading_still_asked_after_another_scenario_set_an_urgent_tier():
    out = triage(**baseline(**SWOLLEN_FOOT))
    assert out.current_tier == URGENT
    assert out.kind == "question" and out.selection.question.id == "glucose_access"


def test_low_reading_found_after_foot_tier_gets_hypo_guidance():
    out = triage(glucose=60, **baseline(**SWOLLEN_FOOT, hypo_treated_3x_still_low=False,
                                        hypo_symptoms_worsening=False))
    assert out.kind == "decision" and out.tier == URGENT and "A1" in out.reported


def test_hypo_scenario_has_no_unclassified_gap_any_more():
    # the old "not able to self-treat" gap is gone: the gate question decides A1 vs emergency
    for gate in (True, False):
        out = triage(glucose=62, **baseline(shaking=True, awake_answering_swallowing=gate,
                                            hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False,
                                            recurrent_hypos=False, hypos_2plus_this_week=False,
                                            severe_past_hypo=False, night_hypos=False, does_not_notice_hypos=False,
                                            recent_reading_below_54=False))
        assert out.kind == "decision" and out.via == "rules"


def test_unresolved_escalation_defaults_to_the_higher_tier():
    h = QuestionHistory()
    h.record_unresolved("hypo_escalation")
    h.record_unresolved("hypo_escalation")
    out = triage(history=h, glucose=62, **baseline(shaking=True))
    assert out.tier == URGENT and out.via == "G4_unresolvable" and out.needs_clinician_review


def test_g4_never_lowers_an_already_triggered_tier():
    h = QuestionHistory()
    h.record_unresolved("foot_skin")
    h.record_unresolved("foot_skin")
    signs = {k: v for k, v in FOOT_CLEAR.items() if k not in ("foot_wound", "foot_blister", "foot_bleeding_callus",
                                                               "foot_wound_not_healing_2wk")}
    out = triage(history=h, glucose=420, **baseline(type_1_diabetes=False, takes_sglt2=False, **signs))
    # skin break unknown after clarification (D4 is urgent at most); B3 already urgent
    assert out.kind == "decision" and out.tier == URGENT
    assert out.uncertainty is not None and out.needs_clinician_review


def test_unsure_about_diagnosis_with_symptoms_does_not_jump_to_emergency():
    h = QuestionHistory()
    h.record_unresolved("diabetes_status")
    h.record_unresolved("diabetes_status")
    out = triage(history=h, glucose="none", **baseline(thirst=True, has_diabetes_diagnosis=None,
                                                       weight_loss=False, slow_healing_sores=False,
                                                       rapid_worsening=False, diarrhoea=False,
                                                       known_high_ketones=False))
    assert out.kind == "decision" and out.tier == ROUTINE and out.via == "G4_unresolvable"


def test_unclassified_policy_still_exists_as_a_safety_net():
    from triage_bot.safety import uncertainty
    d = uncertainty.resolve_unclassified(["A"])
    assert d.tier == EMERGENCY and d.needs_clinician_review
