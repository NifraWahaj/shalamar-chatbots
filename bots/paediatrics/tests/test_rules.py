"""Rule cases: one short case per rule, sent straight to the rules engine (no conversation). Many sit exactly on a booklet cut-off (40 vs 39 breaths, 14 vs 13 days), so an off-by-one
mistake is caught. The cases are in tests/data/vignettes.yaml."""

from pathlib import Path

import pytest
import yaml

from shalamar_paediatrics.rules.engine import Engine

ENGINE = Engine()
CASES = yaml.safe_load((Path(__file__).parent / "data" / "vignettes.yaml").read_text(encoding="utf-8"))
RULES = [(m["id"], c) for m in ENGINE.modules for c in m["classifications"]]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_rule_case(case):
    result = ENGINE.classify(case["facts"])
    names = [f.name for f in result.findings]
    assert result.colour == case["expect_colour"], f"{case['description']}\nfindings: {names}"
    if "expect" in case:
        assert case["expect"] in names, f"expected {case['expect']}, got {names}"
    if case.get("expect_escalated"):
        assert result.escalated, "an answer the parent could not give should count as possible"


def test_every_rule_has_a_case():
    """A rule added without a case of its own fails here."""
    covered = {c.get("expect") for c in CASES}
    missing = [c["name"] for _, c in RULES if c["name"] not in covered]
    assert not missing, f"rules with no rule case: {missing}"


def _yes_no_only(cond) -> bool:
    if isinstance(cond, str):
        return cond in ENGINE.signs and ENGINE.signs[cond]["type"] == "bool"
    if isinstance(cond, dict):
        if set(cond) & {"gt", "gte", "lt", "lte", "not", "always", "ref"}:
            return False
        return all(_yes_no_only(v) for v in cond.values() if not isinstance(v, int))
    if isinstance(cond, list):
        return all(_yes_no_only(c) for c in cond)
    return True


QUIET = [(mid, c) for mid, c in RULES if _yes_no_only(c["when"])]


@pytest.mark.parametrize("module,rule", QUIET, ids=[c["name"] for _, c in QUIET])
def test_rule_stays_quiet_when_its_signs_are_no(module, rule):
    """With every sign it reads answered "no", a rule never fires."""
    facts = {s: False for s, spec in ENGINE.signs.items() if spec["type"] == "bool"}
    assert ENGINE.evaluate(rule["when"], facts) == "FALSE"


def test_no_question_about_a_ruled_out_branch():
    """A parent who says the ear is not draining is not then asked for how many days it has
    drained: the next question is ear pain."""
    from shalamar_paediatrics.rules.questions import needed_questions

    facts = {
        "age_months": 40,
        "unable_to_drink": False,
        "vomits_everything": False,
        "convulsions": False,
        "lethargic_or_unconscious": False,
        "cough_or_difficult_breathing": False,
        "diarrhoea": False,
        "fever": False,
        "ear_problem": True,
        "tender_swelling_behind_ear": False,
        "ear_discharge": False,
    }
    asked = [sign for _, sign in _first_questions(needed_questions, facts)]
    assert "ear_discharge_days" not in asked
    assert asked and asked[0] == "ear_pain", asked


def _first_questions(needed_questions, facts):
    step = next(needed_questions(ENGINE, facts), None)
    return [step] if step else []
