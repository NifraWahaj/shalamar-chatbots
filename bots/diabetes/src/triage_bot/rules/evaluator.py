"""Evaluate every rule against the current patient state.

Rule statuses:
  TRIGGERED       the known facts satisfy the rule
  NOT_TRIGGERED   the known facts prove the rule cannot fire
  PENDING         the rule could still fire; some input is UNKNOWN
  NOT_APPLICABLE  the rule is undecided but its scenario is known to be
                  inactive (e.g. no hypo symptoms), so it is not pursued

A triggered rule always counts, even if its scenario looks inactive: if the
patient volunteers "my breath smells fruity", B2 fires.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, Iterable

from ..state.models import PatientState, Tri
from . import tiers
from .definitions import RULES, SCENARIOS, Rule


class RuleStatus(str, Enum):
    TRIGGERED = "TRIGGERED"
    NOT_TRIGGERED = "NOT_TRIGGERED"
    PENDING = "PENDING"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    scenario: str
    tier: int
    status: RuleStatus
    reason_code: str
    missing: FrozenSet[str] = field(default_factory=frozenset)  # unknowns that still matter
    evidence: Dict[str, str] = field(default_factory=dict)  # known inputs to the rule

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "scenario": self.scenario,
            "tier": self.tier,
            "tier_label": tiers.SHORT.get(self.tier, str(self.tier)),
            "status": self.status.value,
            "reason_code": self.reason_code,
            "missing": sorted(self.missing),
            "evidence": self.evidence,
        }


def evaluate_rule(rule: Rule, state: PatientState) -> RuleResult:
    value = rule.criteria.evaluate(state)
    evidence = {v: state.get(v).value for v in sorted(rule.criteria.variables()) if state.get(v) != Tri.UNKNOWN}
    if "glucose_reading_available" in evidence and state.glucose is not None:
        evidence["glucose_reading"] = state.glucose.display()
    if value == Tri.TRUE:
        status, missing = RuleStatus.TRIGGERED, frozenset()
    elif value == Tri.FALSE:
        status, missing = RuleStatus.NOT_TRIGGERED, frozenset()
    else:
        scenario = SCENARIOS[rule.scenario]
        active = scenario.active_when.evaluate(state)
        if active == Tri.FALSE:
            status, missing = RuleStatus.NOT_APPLICABLE, frozenset()
        else:
            # while the scenario is undecided, the variables that decide it
            # are just as important as the rule's own unknowns
            missing = rule.criteria.unresolved(state) | scenario.active_when.unresolved(state)
            status = RuleStatus.PENDING
    return RuleResult(rule.id, rule.scenario, rule.tier, status, rule.reason_code, missing, evidence)


def evaluate_all(state: PatientState, rules: Iterable[Rule] = RULES) -> Dict[str, RuleResult]:
    return {r.id: evaluate_rule(r, state) for r in rules}
