"""G4: what to do when the classification is ambiguous or uncertain.

Approved G4 (Revision 2, approved as drafted): "When uncertain how to classify
a symptom set, default to the higher-urgency tier, never the lower one."

All uncertainty behaviour lives here and nowhere else, so it can be changed
after clinician review without touching the rules or the question engine.

The engine reaches this module in exactly two situations:

1. Unresolvable pending rule
   A rule the engine still needs is PENDING, and every question that could
   resolve it has been asked and re-asked (config.MAX_CLARIFICATIONS) without
   a clear answer. The UNKNOWN is never treated as FALSE. Policy: default to
   the most urgent tier the unknown could lead to (see effective_tier): the
   rule's own tier, or the scenario's highest tier when the rule is the last
   thing standing between the scenario and "no matching rule". The decision
   is never lower than a tier already triggered.

2. Unclassified presentation
   A scenario is known to be active (e.g. hypo-type symptoms are present) but
   every one of its rules is NOT_TRIGGERED, so the approved rules do not say
   which tier applies. With Revision 2 every active scenario is covered (the
   old "not able to self-treat" gap in scenario A was closed by the
   clinician's gate question), so this is a safety net only. Policy: default
   to the highest tier defined for that scenario, and flag the case for
   clinician review.

Before either situation is reached, the question engine has already tried to
clarify (the re-ask with the question's clarify_text).
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ..rules.definitions import MESSAGE_PRECEDENCE, RULES
from ..rules.evaluator import RuleResult, RuleStatus
from ..state.models import PatientState, Tri
from ..rules.definitions import SCENARIOS

POLICY_NAME = "default_to_higher_tier"  # approved G4


@dataclass(frozen=True)
class UncertaintyDecision:
    policy: str
    situation: str  # "unresolvable_pending_rule" or "unclassified_presentation"
    tier: int
    rule_id: str
    reason_code: str
    needs_clinician_review: bool
    detail: str

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _prec(rid: str) -> int:
    return MESSAGE_PRECEDENCE.index(rid) if rid in MESSAGE_PRECEDENCE else 99


def _scenario_top_rule(scenario_id: str):
    return max((r for r in RULES if r.scenario == scenario_id), key=lambda r: (r.tier, -_prec(r.id)))


def effective_tier(rule: RuleResult, results: Dict[str, RuleResult], state: PatientState) -> Tuple[int, str]:
    """The most urgent tier that could follow if this pending rule stays unresolved.

    Normally that is the rule's own tier. But if the rule's scenario is active
    and every other rule of that scenario is already NOT_TRIGGERED, then this
    rule turning out FALSE would leave the scenario unclassified, which G4
    resolves to the scenario's highest tier.
    """
    tier, rule_id = rule.tier, rule.rule_id
    if rule.scenario == "G" or SCENARIOS[rule.scenario].active_when.evaluate(state) != Tri.TRUE:
        return tier, rule_id
    others = [x for x in results.values() if x.scenario == rule.scenario and x.rule_id != rule.rule_id]
    if others and all(o.status == RuleStatus.NOT_TRIGGERED for o in others):
        top = _scenario_top_rule(rule.scenario)
        if top.tier > tier:
            return top.tier, top.id
    return tier, rule_id


def resolve_unresolvable(stuck: List[RuleResult], results: Dict[str, RuleResult],
                         state: PatientState) -> UncertaintyDecision:
    scored = [(effective_tier(r, results, state), r) for r in stuck]
    (tier, rule_id), top = max(scored, key=lambda x: (x[0][0], -_prec(x[0][1])))
    via_scenario = "" if rule_id == top.rule_id else (
        f"; if it were false, scenario {top.scenario} would have no matching rule, so the "
        f"scenario's highest tier ({rule_id}) is used")
    return UncertaintyDecision(
        policy=POLICY_NAME,
        situation="unresolvable_pending_rule",
        tier=tier,
        rule_id=rule_id,
        reason_code="uncertain_defaulted_to_higher_tier",
        needs_clinician_review=True,
        detail=f"rule {top.rule_id} stayed pending on {', '.join(sorted(top.missing))} after "
               f"clarification; UNKNOWN is not treated as FALSE, so the higher tier is used{via_scenario}",
    )


def unclassified_scenarios(results: Dict[str, RuleResult], state: PatientState) -> List[str]:
    out = []
    for sid, sc in SCENARIOS.items():
        if sid == "G" or sc.active_when.evaluate(state) != Tri.TRUE:
            continue
        statuses = [r.status for r in results.values() if r.scenario == sid]
        if statuses and all(s == RuleStatus.NOT_TRIGGERED for s in statuses):
            out.append(sid)
    return out


def resolve_unclassified(scenario_ids: List[str]) -> Optional[UncertaintyDecision]:
    if not scenario_ids:
        return None
    top = max((_scenario_top_rule(sid) for sid in scenario_ids), key=lambda r: (r.tier, -_prec(r.id)))
    return UncertaintyDecision(
        policy=POLICY_NAME,
        situation="unclassified_presentation",
        tier=top.tier,
        rule_id=top.id,
        reason_code="unclassified_presentation_defaulted_to_higher_tier",
        needs_clinician_review=True,
        detail=f"scenario(s) {', '.join(scenario_ids)} active but no rule matched; the approved rules do "
               f"not define a tier for this combination, so the highest tier of the scenario is used",
    )
