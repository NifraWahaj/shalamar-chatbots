"""The deterministic triage step. Pure function of (state, question history).

  1. evaluate every rule on the current state (rules/definitions.py)
  2. the current level is the highest tier among TRIGGERED rules
     (Tier 1 < Tier 2 < Tier 2-URGENT < Tier 3, see rules/tiers.py)
  3. Tier 3 (emergency) triggered -> final decision, stop questioning. A
                                     rule may still collect one piece of
                                     information AFTER the emergency message
                                     has been given (A3: glucagon at home?)
  4. a PENDING rule could raise
     the level, or belongs to a
     scenario that is (possibly)
     active but not yet classified
     ("blocking")                 -> ask the question that best resolves it
                                     (questions/selector.py); if no remaining
                                     question can resolve a blocking rule and
                                     nothing askable is more urgent, apply the
                                     G4 policy (safety/uncertainty.py)
  5. an active scenario matched
     no rule                      -> G4 unclassified policy
  6. a triggered rule asks for
     extra information ("Also
     ask ...")                    -> ask it once (never changes the tier)
  7. otherwise                    -> final decision at the current level, or
                                     "no matching rule" if nothing triggered

There is no fixed branch: every call re-evaluates every rule from the latest
state, so new information can raise or lower the result on the next turn.
No language model is imported or called anywhere in this package.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..questions.selector import (QuestionHistory, Selection, select_collect, select_question,
                                  unaskable_rules)
from ..rules import tiers
from ..rules.definitions import MESSAGE_PRECEDENCE, RULES_BY_ID, SCENARIOS
from ..rules.evaluator import RuleResult, RuleStatus, evaluate_all
from ..safety import uncertainty as g4_policy
from ..state.models import PatientState, Tri


@dataclass
class TriageOutcome:
    kind: str  # "decision" | "question" | "no_matching_rule"
    results: Dict[str, RuleResult]
    triggered: List[str] = field(default_factory=list)  # highest tier first
    current_tier: int = 0
    tier: Optional[int] = None  # final tier when kind == "decision"
    primary_rule: Optional[str] = None
    reason_code: Optional[str] = None
    via: Optional[str] = None  # "rules" | "G4_unresolvable" | "G4_unclassified"
    blocking: List[str] = field(default_factory=list)
    selection: Optional[Selection] = None
    follow_up: Optional[Selection] = None  # question asked after an emergency decision
    uncertainty: Optional[g4_policy.UncertaintyDecision] = None

    @property
    def needs_clinician_review(self) -> bool:
        return self.uncertainty is not None and self.uncertainty.needs_clinician_review

    @property
    def reported(self) -> List[str]:
        """Triggered rules whose guidance is shown: a more specific band supersedes its parent."""
        superseded = set()
        for rid in self.triggered:
            superseded |= set(RULES_BY_ID[rid].supersedes)
        return [r for r in self.triggered if r not in superseded]

    def decision_dict(self) -> Optional[dict]:
        if self.kind != "decision":
            return None
        return {
            "tier": self.tier,
            "tier_label": tiers.label(self.tier),
            "rule_id": self.primary_rule,
            "reason_code": self.reason_code,
            "via": self.via,
            "all_triggered": self.triggered,
            "reported": self.reported,
            # one decision: the deciding rule sets the outcome; the others only add
            # self-care actions or "at the same visit" checks
            "decided_by": self.primary_rule,
            "same_level": [r for r in self.reported if r != self.primary_rule
                           and RULES_BY_ID[r].tier == self.tier],
            "outranked": [r for r in self.reported if RULES_BY_ID[r].tier < (self.tier or 0)],
            "needs_clinician_review": self.needs_clinician_review,
        }

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "rules_evaluated": {k: v.status.value for k, v in self.results.items()},
            "rule_details": {k: v.to_dict() for k, v in self.results.items()},
            "triggered": self.triggered,
            "current_tier": self.current_tier,
            "current_tier_label": tiers.label(self.current_tier),
            "blocking_pending": self.blocking,
            "question_selected": (self.selection or self.follow_up).to_dict()
            if (self.selection or self.follow_up) else None,
            "uncertainty_policy": self.uncertainty.to_dict() if self.uncertainty else None,
            "decision": self.decision_dict(),
        }


def _prec(rid: str) -> int:
    return MESSAGE_PRECEDENCE.index(rid) if rid in MESSAGE_PRECEDENCE else 99


def _is_blocking(rule: RuleResult, results: Dict[str, RuleResult], state: PatientState, current: int) -> bool:
    """A pending rule is worth a question when resolving it could matter.

    1. it (or the G4 default it could lead to) is more urgent than the tier
       already reached, or
    2. its scenario is active, or could still be active (e.g. it depends on a
       glucose reading not yet given), and none of that scenario's rules has
       triggered yet. Every scenario that applies must end up classified, so
       the patient gets its guidance (e.g. hypo treatment steps even when a
       foot problem already sets an urgent review), and a concerning reading
       is never missed because another scenario already set the level.
    """
    if g4_policy.effective_tier(rule, results, state)[0] > current:
        return True
    if rule.scenario == "G" or SCENARIOS[rule.scenario].active_when.evaluate(state) == Tri.FALSE:
        return False
    return not any(r.status == RuleStatus.TRIGGERED for r in results.values() if r.scenario == rule.scenario)


def run_triage(state: PatientState, history: QuestionHistory) -> TriageOutcome:
    results = evaluate_all(state)
    fired = sorted((r for r in results.values() if r.status == RuleStatus.TRIGGERED),
                   key=lambda r: (-r.tier, _prec(r.rule_id)))
    triggered = [r.rule_id for r in fired]
    current = fired[0].tier if fired else 0
    out = TriageOutcome(kind="question", results=results, triggered=triggered, current_tier=current)
    # the primary (first-worded) rule is never one superseded by a more specific band
    fired = [r for r in fired if r.rule_id in out.reported] or fired

    def decide(tier, rule_id, reason, via):
        out.kind, out.tier, out.primary_rule, out.reason_code, out.via = "decision", tier, rule_id, reason, via
        return out

    # early stop: nothing can be more urgent than an emergency
    if current == tiers.EMERGENCY:
        decide(tiers.EMERGENCY, fired[0].rule_id, fired[0].reason_code, "rules")
        out.follow_up = select_collect(out.reported, state, history)
        return out

    blocking = [r for r in results.values() if r.status == RuleStatus.PENDING
                and _is_blocking(r, results, state, current)]
    out.blocking = sorted((r.rule_id for r in blocking), key=_prec)
    if blocking:
        stuck = unaskable_rules(blocking, state, history)
        askable = [r for r in blocking if r not in stuck]

        def worst(rules):
            return max(g4_policy.effective_tier(r, results, state)[0] for r in rules)

        # G4 applies as soon as further questions cannot lead to anything more
        # urgent than the unknown we are stuck on
        if stuck and (not askable or worst(stuck) >= worst(askable)):
            g4 = g4_policy.resolve_unresolvable(stuck, results, state)
            out.uncertainty = g4
            if g4.tier > current:
                return decide(g4.tier, g4.rule_id, g4.reason_code, "G4_unresolvable")
            # the unknown cannot raise the result: decide on the triggered rules,
            # keeping the uncertainty in the audit for clinician review
            if fired:
                return decide(current, fired[0].rule_id, fired[0].reason_code, "rules")
            out.kind = "no_matching_rule"
            return out
        sel = select_question(askable, state, history)
        if sel is None:  # defensive: askable rules always have a question
            g4 = g4_policy.resolve_unresolvable(blocking, results, state)
            out.uncertainty = g4
            return decide(max(g4.tier, current), g4.rule_id, g4.reason_code, "G4_unresolvable")
        out.selection = sel
        return out

    g4 = g4_policy.resolve_unclassified(g4_policy.unclassified_scenarios(results, state))
    if g4 is not None and g4.tier > current:
        out.uncertainty = g4
        return decide(g4.tier, g4.rule_id, g4.reason_code, "G4_unclassified")

    if fired:
        collect = select_collect(out.reported, state, history)
        if collect is not None:
            out.selection = collect
            return out
        return decide(current, fired[0].rule_id, fired[0].reason_code, "rules")
    out.kind = "no_matching_rule"
    return out
