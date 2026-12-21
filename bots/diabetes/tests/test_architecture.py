"""Structural guarantees: separation of concerns, determinism, provisional rules."""

import ast
import pathlib

import pytest

from triage_bot.questions.definitions import QUESTIONS
from triage_bot.responses import templates as T
from triage_bot.responses.renderer import rule_block
from triage_bot.rules.definitions import MESSAGE_PRECEDENCE, RULES
from triage_bot.rules.tiers import EMERGENCY, HOME, ROUTINE, URGENT
from triage_bot.state.variables import VARIABLES

from conftest import Chat, triage

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "triage_bot"
DECISION_PACKAGES = ["state", "rules", "engine", "questions", "safety", "readings"]


def _imports(path: pathlib.Path):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name
        elif isinstance(node, ast.ImportFrom):
            yield ("." * node.level) + (node.module or "")


@pytest.mark.parametrize("pkg", DECISION_PACKAGES)
def test_decision_code_never_imports_the_nlu_or_a_model(pkg):
    for f in (SRC / pkg).glob("*.py"):
        for name in _imports(f):
            assert "nlu" not in name and "openai" not in name and "httpx" not in name, (f, name)


def test_nlu_never_imports_the_rule_engine():
    for f in (SRC / "nlu").glob("*.py"):
        for name in _imports(f):
            assert "rules" not in name and "engine" not in name, (f, name)


def test_every_rule_variable_is_askable():
    asked = set()
    for q in QUESTIONS:
        asked |= set(q.affects)
    for r in RULES:
        missing = set(r.criteria.variables()) - asked
        assert not missing, (r.id, missing)


def test_every_criteria_variable_is_used_by_a_rule():
    used = set()
    for r in RULES:
        used |= set(r.criteria.variables())
    criteria = {n for n, v in VARIABLES.items() if v.role == "criteria"}
    assert criteria == used  # no orphan variables, no rule reads an undeclared one
    # collect / flow variables never change a tier
    assert not used & {n for n, v in VARIABLES.items() if v.role != "criteria"}


def test_collect_variables_belong_to_a_rule_that_asks_for_them():
    collected = set()
    for r in RULES:
        collected |= set(r.collect)
    assert {n for n, v in VARIABLES.items() if v.role == "collect"} <= collected | {"takes_sglt2"}


def test_every_approved_rule_is_implemented():
    # every row of the approved spreadsheet (Revision 2) that sets a tier
    assert {r.source_rule for r in RULES} == {"G1", "A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2",
                                              "D1", "D2", "D3", "D4"}
    assert all(r.approved for r in RULES)
    assert set(MESSAGE_PRECEDENCE) == {r.id for r in RULES}


def test_tiers_match_the_approved_spreadsheet():
    tiers = {r.id: r.tier for r in RULES}
    assert tiers == {
        "G1": EMERGENCY, "A3": EMERGENCY, "B2": EMERGENCY, "C2": EMERGENCY, "D3": EMERGENCY, "D2-ESC": EMERGENCY,
        "A1-U": URGENT, "A2": URGENT, "A2-48H": URGENT, "B3-24H": URGENT, "B3-SAMEDAY": URGENT, "C1-U": URGENT,
        "D2-SAMEDAY": URGENT, "D2-48H": URGENT, "D4": URGENT,
        "B1": ROUTINE, "B3-ROUTINE": ROUTINE, "C1": ROUTINE, "C1-FEWDAYS": ROUTINE,
        "A1": HOME, "D1": HOME,
    }


def test_every_rule_has_patient_wording():
    from conftest import make_state
    for r in RULES:
        if r.tier == EMERGENCY:
            assert r.id in T.EMERGENCY_FRAMING
        else:
            assert rule_block(r.id, make_state(glucose=150)).startswith("*")


def test_glucose_thresholds_are_exactly_the_approved_ones():
    import re
    text = (SRC / "rules" / "definitions.py").read_text()
    used = {float(x) for x in re.findall(r'Glucose\("[<>=]+",\s*(\d+)\)', text)}
    assert used == {54, 70, 200, 250, 300, 400}


def test_engine_is_deterministic():
    a = triage(shaking=True, thirst=True).to_dict()
    b = triage(shaking=True, thirst=True).to_dict()
    assert a == b


def test_same_conversation_same_audit():
    def run():
        c = Chat("x")
        for t in ("I'm shaking and thirsty", "yes", "none", "yes", "none", "yes"):
            c.say(t)
        return [{k: v for k, v in r.items() if k != "timestamp"} for r in c.session.audit]
    assert run() == run()
