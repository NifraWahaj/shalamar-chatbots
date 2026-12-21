"""Question engine: registry, answer mapping, and next-question selection."""

import pytest

from triage_bot.questions.definitions import QUESTIONS, QUESTIONS_BY_ID
from triage_bot.questions.mapper import map_answer, parse_typed_answer, presented_options
from triage_bot.questions.selector import QuestionHistory
from triage_bot.rules.tiers import EMERGENCY, URGENT
from triage_bot.state.models import Tri

from conftest import baseline, make_state, triage

SAFE = dict(awake_answering_swallowing=True, responding_normally=True, cannot_be_woken=False,
            unable_to_swallow=False)


# --- registry ------------------------------------------------------------------

def test_registry_fields_are_complete():
    for q in QUESTIONS:
        assert q.id and q.text and q.kind in ("single", "multi", "glucose") and q.options
        assert q.affects, q.id
        assert q.resolves, q.id
        assert isinstance(q.priority, int)


def test_gate_question_uses_the_clinicians_wording():
    q = QUESTIONS_BY_ID["safety_gate"]
    assert "awake, answering you and able to swallow" in q.text
    assert [o.label for o in q.options][:3] == ["Yes", "No", "I'm not sure"]
    assert q.priority == 100 and q.safety_critical
    no = dict(q.option("no").sets)
    assert no == {"awake_answering_swallowing": "false"}


def test_symptom_screen_is_multi_select_with_atomic_variables():
    q = QUESTIONS_BY_ID["symptom_screen"]
    assert q.kind == "multi"
    vars_ = [o.var for o in q.options if o.var]
    assert len(vars_) == len(set(vars_)) >= 13
    assert {"unable_to_drink", "fruity_breath", "foot_problem"} <= set(vars_)


def test_glucose_questions():
    q = QUESTIONS_BY_ID["glucose_value"]
    assert q.kind == "glucose" and {o.id for o in q.options} == {"hi", "lo", "cannot_check"}
    access = QUESTIONS_BY_ID["glucose_access"]
    # "not sure whether I have a meter" means no reading is available, never a stuck question
    assert dict(access.option("not_sure").sets)["glucose_reading_available"] == "false"


def test_ketone_options_cover_urine_and_blood():
    labels = [o.label for o in QUESTIONS_BY_ID["ketones"].options]
    assert any("Urine" in l and "2+" in l for l in labels) and any("Blood" in l and "3.0" in l for l in labels)


# --- mapping -------------------------------------------------------------------

def test_gate_yes_sets_every_safety_variable_it_covers():
    q = QUESTIONS_BY_ID["safety_gate"]
    facts = {f.variable: f.value for f in map_answer(q, q.options, ["yes"]).facts}
    assert facts == {"awake_answering_swallowing": Tri.TRUE, "responding_normally": Tri.TRUE,
                     "cannot_be_woken": Tri.FALSE, "unable_to_swallow": Tri.FALSE}


def test_other_goes_to_free_text_without_facts():
    q = QUESTIONS_BY_ID["safety_gate"]
    m = map_answer(q, q.options, ["other"], "she is awake but can't swallow")
    assert m.facts == [] and m.free_text == "she is awake but can't swallow"


def test_multi_select_sets_each_ticked_symptom_true():
    q = QUESTIONS_BY_ID["symptom_screen"]
    shown = presented_options(q, make_state())
    m = map_answer(q, shown, ["shaking", "sweating", "vomiting"])
    facts = {f.variable: f.value for f in m.facts}
    assert facts["shaking"] == facts["sweating"] == facts["vomiting"] == Tri.TRUE
    assert facts["thirst"] == Tri.FALSE  # shown but not ticked
    assert "unconscious" not in facts  # not part of this question


def test_none_of_these_sets_only_this_questions_options_false():
    q = QUESTIONS_BY_ID["foot_infection"]
    shown = presented_options(q, make_state())
    s = make_state()
    for f in map_answer(q, shown, ["none"]).facts:
        s.set(f.variable, f.value, "t")
    assert all(s.get(o.var) == Tri.FALSE for o in q.options if o.var)
    assert s.get("vomiting") == Tri.UNKNOWN and s.get("fever") == Tri.UNKNOWN


def test_not_sure_on_multi_select_keeps_unknown():
    q = QUESTIONS_BY_ID["safety_events"]
    m = map_answer(q, q.options, ["not_sure"])
    assert {f.value for f in m.facts} == {Tri.UNKNOWN}


def test_multi_select_only_shows_unknown_boxes():
    q = QUESTIONS_BY_ID["symptom_screen"]
    shown = [o.id for o in presented_options(q, make_state(shaking=True, thirst=False))]
    assert "shaking" not in shown and "thirst" not in shown and "sweating" in shown


@pytest.mark.parametrize("text,expected", [
    ("yes", ["yes"]), ("Haan", ["yes"]), ("nahi", ["no"]), ("not sure", ["not_sure"]),
    ("pata nahi", ["not_sure"]), ("2", ["no"]), ("she is awake but can't swallow", None),
    ("yes but she is very sleepy", None),
])
def test_typed_replies_single(text, expected):
    q = QUESTIONS_BY_ID["safety_gate"]
    assert parse_typed_answer(q, list(q.options), text) == expected


@pytest.mark.parametrize("text,expected", [
    ("1, 3", ["shaking", "hunger"]), ("none", ["none"]), ("no", ["none"]), ("I'm shaking", None),
])
def test_typed_replies_multi(text, expected):
    q = QUESTIONS_BY_ID["symptom_screen"]
    shown = presented_options(q, make_state())
    assert parse_typed_answer(q, shown, text) == expected


@pytest.mark.parametrize("text,expected", [("hi", ["hi"]), ("LO", ["lo"]), ("skip", ["cannot_check"]),
                                           ("2", None), ("145", None)])
def test_typed_numbers_on_the_reading_question_are_readings_not_option_numbers(text, expected):
    q = QUESTIONS_BY_ID["glucose_value"]
    assert parse_typed_answer(q, list(q.options), text) == expected


def test_glucose_answers_map_to_reading_updates():
    q = QUESTIONS_BY_ID["glucose_value"]
    assert map_answer(q, q.options, [], other_text="420").reading.reading.mg_dl == 420
    assert map_answer(q, q.options, [], other_text="25").reading.action == "need_unit"
    assert map_answer(q, q.options, [], other_text="hello").reading.action == "unreadable"
    assert map_answer(q, q.options, ["cannot_check"]).reading.action == "none"
    assert map_answer(q, q.options, ["hi"]).reading.reading.kind == "HI"


def test_unit_answer_completes_the_pending_number():
    q = QUESTIONS_BY_ID["glucose_unit"]
    s = make_state()
    s.glucose_pending = {"value": 25.0, "raw": "25"}
    assert map_answer(q, q.options, ["mmol_l"], state=s).reading.reading.mg_dl == 450
    assert map_answer(q, q.options, ["mg_dl"], state=s).reading.reading.mg_dl == 25
    assert map_answer(q, q.options, ["not_sure"], state=s).reading.action == "none"


# --- selection -----------------------------------------------------------------

def test_first_question_is_the_gate():
    assert triage().selection.question.id == "safety_gate"


def test_safety_before_anything_else():
    out = triage(shaking=True)
    assert out.selection.question.id == "safety_gate" and out.selection.target_tier == EMERGENCY


def test_selection_explains_why():
    d = triage(shaking=True).selection.to_dict()
    assert d["question_id"] == "safety_gate" and "awake_answering_swallowing" in d["missing_variables"]
    assert d["target_rule"] in ("G1", "A3") and "pending" in d["why"] and d["purpose"] == "resolve"


def test_reading_asked_even_when_there_are_no_symptoms():
    out = triage(**baseline())
    assert out.selection.question.id == "glucose_access"


def test_glucometer_yes_leads_to_the_reading_not_the_same_question_again():
    out = triage(**baseline(has_glucometer=True))
    assert out.selection.question.id == "glucose_value"


def test_unit_question_only_when_the_unit_is_unclear():
    s = baseline(has_glucometer=True, glucose_unit_unclear=True)
    assert triage(**s).selection.question.id == "glucose_unit"


def test_hypo_history_not_asked_when_there_is_no_low():
    out = triage(glucose=150, **baseline())
    assert out.kind != "question" or not out.selection.question.id.startswith("hypo")


def test_irrelevant_questions_are_not_asked():
    # diagnosed, thirsty, no meter: no foot or hypo questions; medicines (SGLT2?)
    # and then the type decide whether ketones need asking
    out = triage(glucose="none", **baseline(thirst=True))
    assert out.selection.question.id == "medicines"


def test_questions_that_cannot_change_the_tier_are_skipped():
    # LO reading already sets an urgent review; the hypo history (also urgent) is not asked
    from conftest import LO
    out = triage(glucose=LO, **baseline(shaking=True))
    assert out.kind == "decision" and out.tier == URGENT


def test_answered_questions_are_not_repeated():
    out = triage(glucose=62, **baseline(shaking=True, hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False))
    assert out.selection.question.id == "hypo_frequency"
    out = triage(glucose=62, **baseline(shaking=True, hypo_treated_3x_still_low=False, hypo_symptoms_worsening=False,
                                        recurrent_hypos=False, hypos_2plus_this_week=False))
    assert out.selection.question.id == "hypo_history"


def test_clarification_then_exhaustion_of_a_safety_question_escalates():
    h = QuestionHistory()
    h.record_unresolved("safety_gate")
    sel = triage(history=h, shaking=True).selection
    assert sel.question.id == "safety_gate" and sel.is_clarification
    h.record_unresolved("safety_gate")
    out = triage(history=h, shaking=True)
    assert out.kind == "decision" and out.via == "G4_unresolvable" and out.tier == EMERGENCY


def test_history_resets_when_new_information_arrives():
    h = QuestionHistory()
    h.record_unresolved("safety_gate")
    h.record_unresolved("safety_gate")
    assert h.is_exhausted("safety_gate")
    h.reset_for_variables(["awake_answering_swallowing"])
    assert not h.is_exhausted("safety_gate")


def test_free_text_option_is_hidden_from_the_patient():
    # presentation only: typing is done in the message box like WhatsApp; the
    # option still exists for the backend
    from triage_bot.responses.renderer import question_as_text, question_payload
    for q in QUESTIONS:
        payload = question_payload(q, make_state(), False)
        ids = [o["id"] for o in payload["options"]]
        assert "other" not in ids, q.id
        assert "type your answer" not in question_as_text(payload).lower(), q.id
