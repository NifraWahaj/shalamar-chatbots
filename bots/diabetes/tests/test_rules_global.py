"""G1 global override (approved Revision 2) and its interaction with every scenario."""

import pytest

from triage_bot.rules.tiers import EMERGENCY

from conftest import baseline, statuses, triage


@pytest.mark.parametrize("feature", [
    dict(unconscious=True), dict(seizure=True), dict(cannot_be_woken=True), dict(responding_normally=False),
    dict(unable_to_swallow=True), dict(very_drowsy=True),
    dict(awake_answering_swallowing=False),  # "No" to the A1 gate question
])
def test_every_g1_trigger_is_tier3(feature):
    out = triage(**baseline(**feature))
    assert out.kind == "decision" and out.tier == EMERGENCY and "G1" in out.triggered


def test_g1_alone_with_nothing_else_known():
    out = triage(very_drowsy=True)
    assert out.tier == EMERGENCY and out.primary_rule == "G1" and out.selection is None


def test_g1_with_hypo_symptoms_is_worded_as_a3_but_g1_is_recorded():
    out = triage(shaking=True, unable_to_swallow=True)
    assert out.primary_rule == "A3" and {"A3", "G1"} <= set(out.triggered)


def test_g1_overrides_a_lower_tier_already_reached():
    out = triage(**baseline(foot_problem=True, foot_redness=True, seizure=True))
    assert out.tier == EMERGENCY


def test_safe_gate_rules_g1_out():
    assert statuses(**baseline())["G1"] == "NOT_TRIGGERED"


def test_unknown_gate_keeps_g1_pending_not_ruled_out():
    s = statuses(**baseline(awake_answering_swallowing=None))
    assert s["G1"] == "PENDING"


def test_a3_offers_glucagon_question_only_after_the_emergency_decision():
    out = triage(shaking=True, unconscious=True)
    assert out.kind == "decision" and out.tier == EMERGENCY
    assert out.follow_up is not None and out.follow_up.question.id == "glucagon"
    assert out.follow_up.purpose == "collect"


def test_glucagon_is_not_asked_for_non_hypo_emergencies():
    out = triage(**baseline(vomiting=True))
    assert out.tier == EMERGENCY and out.follow_up is None
