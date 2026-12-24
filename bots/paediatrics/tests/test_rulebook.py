"""Rulebook checks: knowledge/imci_rules.yaml is complete and consistent. A rule that reads a
question that does not exist, a rule with no source, or a check-in for a rule that does not
exist would otherwise only show up when a family hit it."""

import re
from pathlib import Path

import pytest
import yaml

from shalamar_paediatrics.paths import KNOWLEDGE, MEDIA
from shalamar_paediatrics.rules.engine import Engine

ROOT = Path(__file__).resolve().parents[3]  # the project folder
RULES = yaml.safe_load((KNOWLEDGE / "imci_rules.yaml").read_text(encoding="utf-8"))
ENGINE = Engine()
CLASSES = {c["name"]: (m, c) for m in ENGINE.modules for c in m["classifications"]}
BOOKLET_PAGES = 67  # the 2019 chart booklet
PAGE = re.compile(r"IMNCI p\.?\s*(\d+)")


def _names_in(cond, out):
    if isinstance(cond, str):
        out.add(cond)
    elif isinstance(cond, list):
        for c in cond:
            _names_in(c, out)
    elif isinstance(cond, dict):
        for key, val in cond.items():
            if key in ("gt", "gte", "lt", "lte"):
                out.add(val[0])
            elif key == "ref":
                out.add(("derived", val))
            elif key not in ("always", "at_least"):
                _names_in(val, out)
    return out


@pytest.mark.parametrize("name", list(CLASSES))
def test_rule_reads_only_real_questions(name):
    _, rule = CLASSES[name]
    unknown = [
        n
        for n in _names_in(rule["when"], set())
        if (n[1] not in ENGINE.derived if isinstance(n, tuple) else n not in ENGINE.signs)
    ]
    assert not unknown, f"{name} reads unknown questions: {unknown}"


@pytest.mark.parametrize("name", list(CLASSES))
def test_rule_has_a_source_and_a_plain_name(name):
    module, rule = CLASSES[name]
    source = rule.get("source") or module.get("source", "")
    assert source, f"{name} has no source"
    if not rule.get("supplementary"):
        pages = [int(p) for p in PAGE.findall(source)]
        assert pages and all(1 <= p <= BOOKLET_PAGES for p in pages), f"{name}: no booklet page in {source!r}"
    else:
        assert "IMNCI" not in source.split("(")[0] or "not IMNCI" in source, f"{name} is marked not IMNCI"
    assert name in RULES["display"]["classifications"], f"{name} has no plain name for staff"


@pytest.mark.parametrize("sign", [n for n, s in ENGINE.signs.items() if s.get("asked") is not False])
def test_question_is_complete(sign):
    spec = ENGINE.signs[sign]
    assert spec.get("question"), f"{sign} has no question"
    assert spec.get("type") in ("bool", "number"), f"{sign} has no type"
    assert sign in RULES["display"]["signs"], f"{sign} has no plain wording for staff"
    if spec.get("image"):
        assert (MEDIA / spec["image"]).is_file(), f"{sign}: picture {spec['image']} is missing"


def test_every_question_is_used_by_a_rule():
    used = set()
    for module in ENGINE.modules:
        if module.get("gated_by"):
            used.add(module["gated_by"])
        for rule in module["classifications"]:
            used |= {n for n in _names_in(rule["when"], set()) if isinstance(n, str)}
    for d in ENGINE.derived.values():
        used |= {n for n in _names_in(d.get("from", d), set()) if isinstance(n, str)}
    used |= {n for n, s in ENGINE.signs.items() if s.get("record_only")}
    assert not set(ENGINE.signs) - used, f"questions no rule uses: {sorted(set(ENGINE.signs) - used)}"


def test_check_ins_point_to_real_rules():
    block = RULES["checkins"]
    for name, entry in block["by_classification"].items():
        assert name in CLASSES, f"check-in for an unknown rule: {name}"
        assert entry.get("visit") in ("always", "if_not_improving", "if_fever_persists"), name
        assert 1 <= entry["days"] <= 30, name
    assert block["max_days"] == 3, "Shalamar: check within 72 hours"
    assert block["default"]["days"] == 3


def test_home_care_steps_come_from_the_booklet():
    for key, entry in RULES["home_care"]["by_classification"].items():
        for name in [] if entry.get("any_outcome") else entry.get("classifications", [key]):
            assert name in CLASSES, f"home care for an unknown rule: {name}"
        assert PAGE.search(entry["source"]), f"home care '{key}' has no booklet page"
        assert entry["steps"], key


def test_no_emergency_rule_has_home_care_or_a_check_in():
    for name, (_, rule) in CLASSES.items():
        if rule["colour"] == "pink":
            assert name not in RULES["checkins"]["by_classification"], name
            assert name not in RULES["home_care"]["by_classification"], name
