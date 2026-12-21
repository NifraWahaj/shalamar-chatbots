"""TRUE / FALSE / UNKNOWN state and three-valued rule logic."""

import pytest

from triage_bot.rules.logic import AllOf, AnyOf, Not, Var
from triage_bot.state.manager import Fact, apply_facts
from triage_bot.state.models import PatientState, Tri
from triage_bot.state.variables import VARIABLES

from conftest import make_state, statuses

T, F, U = Tri.TRUE, Tri.FALSE, Tri.UNKNOWN


def test_every_variable_starts_unknown():
    s = PatientState()
    assert set(s.values) == set(VARIABLES)
    assert all(v == U for v in s.values.values())


def test_unknown_is_not_false():
    assert U != F
    with pytest.raises(TypeError):
        bool(U)  # cannot be silently used as a falsy value
    with pytest.raises(TypeError):
        if make_state().get("vomiting"):
            pass


def test_parse():
    assert Tri.parse(True) == T and Tri.parse("false") == F and Tri.parse(None) == U
    with pytest.raises(ValueError):
        Tri.parse("sometimes")


def test_unknown_variable_rejected():
    with pytest.raises(KeyError):
        PatientState().get("glucose_level")


def test_set_records_history():
    s = PatientState()
    s.set("vomiting", False, "answer:q", 1)
    s.set("vomiting", True, "nlu:keyword", 2)
    assert [(c.previous, c.new, c.source) for c in s.history] == [(U, F, "answer:q"), (F, T, "nlu:keyword")]
    assert s.set("vomiting", True, "again", 3) is None  # no change, no record


def test_nlu_unknown_never_lowers_true_but_reopens_false():
    s = make_state(vomiting=True, thirst=False)
    apply_facts(s, [Fact("vomiting", U, "nlu", "nlu"), Fact("thirst", U, "nlu", "nlu")], 1)
    assert s.get("vomiting") == T
    assert s.get("thirst") == U


def test_answer_unknown_is_applied():
    s = make_state(unable_to_swallow=False)
    apply_facts(s, [Fact("unable_to_swallow", U, "answer", "answer:safety_swallow")], 1)
    assert s.get("unable_to_swallow") == U


def test_latest_explicit_statement_wins():
    s = make_state(vomiting=False)
    changes = apply_facts(s, [Fact("vomiting", T, "nlu", "nlu:keyword")], 2)
    assert s.get("vomiting") == T
    assert changes[0].to_dict()["previous"] == "false" and changes[0].to_dict()["new"] == "true"


@pytest.mark.parametrize("a,b,any_,all_", [
    (T, T, T, T), (T, F, T, F), (T, U, T, U),
    (F, F, F, F), (F, U, U, F), (U, U, U, U),
])
def test_kleene_truth_tables(a, b, any_, all_):
    s = make_state(vomiting=a, abdominal_pain=b)
    assert AnyOf(Var("vomiting"), Var("abdominal_pain")).evaluate(s) == any_
    assert AllOf(Var("vomiting"), Var("abdominal_pain")).evaluate(s) == all_


def test_not_keeps_unknown():
    assert Not(Var("vomiting")).evaluate(make_state()) == U
    assert Not(Var("vomiting")).evaluate(make_state(vomiting=True)) == F


def test_unresolved_prunes_decided_branches():
    expr = AnyOf(Var("vomiting"), AllOf(Var("thirst"), Var("fatigue")))
    s = make_state(thirst=False)
    assert expr.unresolved(s) == {"vomiting"}  # fatigue can no longer matter
    s2 = make_state(vomiting=True)
    assert expr.unresolved(s2) == set()


def test_spec_47_unknown_inputs_give_pending_not_not_triggered():
    # vomiting UNKNOWN, abdominal_pain FALSE, breathing_changes UNKNOWN
    st = statuses(thirst=True, has_diabetes_diagnosis=True, vomiting=None, abdominal_pain=False,
                  breathing_changes=None)
    assert st["B2"] == "PENDING"
    assert st["B1"] == "PENDING"


def test_rule_is_not_triggered_only_when_proven():
    st = statuses(thirst=True, has_diabetes_diagnosis=True, vomiting=False, abdominal_pain=False,
                  breathing_changes=False, fruity_breath=False, unable_to_drink=False, known_high_ketones=False,
                  confused_or_drowsy=False, glucose="none")
    assert st["B2"] == "NOT_TRIGGERED"
    assert st["B1"] == "TRIGGERED"
    # without the reading question answered, B1 (no meter) vs B3 (bands) is still open
    st = statuses(thirst=True, has_diabetes_diagnosis=True, vomiting=False, abdominal_pain=False,
                  breathing_changes=False, fruity_breath=False, unable_to_drink=False, known_high_ketones=False,
                  confused_or_drowsy=False)
    assert st["B1"] == "PENDING"


# --- numeric glucose and the new operators ------------------------------------------

def test_glucose_comparison_is_unknown_until_asked_false_without_a_reading():
    from triage_bot.rules.logic import Glucose
    from triage_bot.state.models import Tri
    g = Glucose(">=", 400)
    assert g.evaluate(make_state()) == Tri.UNKNOWN
    assert g.unresolved(make_state()) == {"glucose_reading_available"}
    assert g.evaluate(make_state(glucose="none")) == Tri.FALSE
    assert g.evaluate(make_state(glucose=420)) == Tri.TRUE
    assert g.evaluate(make_state(glucose=399)) == Tri.FALSE


def test_hi_and_lo_sit_beyond_every_threshold():
    from conftest import HI, LO
    from triage_bot.rules.logic import Glucose
    from triage_bot.state.models import Tri
    assert Glucose(">=", 400).evaluate(make_state(glucose=HI)) == Tri.TRUE
    assert Glucose("<", 54).evaluate(make_state(glucose=LO)) == Tri.TRUE
    assert Glucose("<", 70).evaluate(make_state(glucose=HI)) == Tri.FALSE


def test_gated_input_counts_as_absent_only_when_the_gate_is_false():
    from triage_bot.rules.logic import Gated
    from triage_bot.state.models import Tri
    expr = Gated(Var("type_1_diabetes"), Var("known_high_ketones"))
    assert expr.evaluate(make_state(type_1_diabetes=False)) == Tri.FALSE
    assert expr.evaluate(make_state(type_1_diabetes=True)) == Tri.UNKNOWN
    assert expr.unresolved(make_state(type_1_diabetes=True)) == {"known_high_ketones"}
    assert expr.unresolved(make_state()) == {"type_1_diabetes", "known_high_ketones"}
    # a volunteered high reading always counts, gate or no gate
    assert expr.evaluate(make_state(type_1_diabetes=False, known_high_ketones=True)) == Tri.TRUE


def test_possibly_is_false_only_when_known_false():
    from triage_bot.rules.logic import Possibly
    from triage_bot.state.models import Tri
    p = Possibly(Var("has_diabetes_diagnosis"))
    assert p.evaluate(make_state()) == Tri.TRUE
    assert p.evaluate(make_state(has_diabetes_diagnosis=False)) == Tri.FALSE


def test_reading_is_recorded_in_the_change_history():
    from conftest import mg
    from triage_bot.state.manager import apply_reading
    s = make_state()
    changes = apply_reading(s, mg(250), "answer:glucose_value", 3)
    assert [c.variable for c in changes][:2] == ["glucose_reading", "glucose_reading_available"]
    assert changes[0].to_dict()["new"] == "250 mg/dL" and changes[0].to_dict()["previous"] == "none"
