"""Choose the next question. This module never decides a tier.

Input: the rules that are PENDING and could raise the current urgency
("blocking" rules), the patient state and the question history.

A question is a candidate when:
  1. it is relevant (its relevant_when condition is TRUE, or it has none)
  2. it is not exhausted (see QuestionHistory)
  3. at least one variable it asks about is UNKNOWN and is one of the
     unknowns that still matter to a blocking rule

Candidates are ranked by:
  1. the highest tier among the blocking rules it can resolve
     (a question that can settle a Tier 3 rule beats one that can only settle
     a Tier 2 rule - "can you swallow?" is asked before "night hypos?")
  2. safety-critical flag
  3. registry priority
  4. registry order (deterministic tie-break)
"""

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from .. import config
from ..rules import tiers
from ..rules.definitions import MESSAGE_PRECEDENCE, RULES_BY_ID
from ..rules.evaluator import RuleResult
from ..state.models import PatientState, Tri
from ..state.variables import G1_VARIABLES
from .definitions import QUESTIONS, Question
from .mapper import presented_variables


@dataclass
class QuestionHistory:
    """What has been asked, and how many times without getting an answer.

    `unresolved_attempts` counts replies to a question that did not settle any
    of its variables ("I'm not sure", or free text that could not be mapped).
    A question may be re-asked config.MAX_CLARIFICATIONS times; after that it
    is exhausted and the G4 uncertainty policy takes over. If a variable the
    question covers is later changed or re-opened by new information, the
    count resets so the question can be asked again.
    """

    asked: Dict[str, int] = field(default_factory=dict)
    unresolved_attempts: Dict[str, int] = field(default_factory=dict)
    # questions answered "not sure" where that is a complete answer (accept_unknown)
    accepted_unknown: set = field(default_factory=set)

    def record_asked(self, qid: str) -> None:
        self.asked[qid] = self.asked.get(qid, 0) + 1

    def record_unresolved(self, qid: str) -> None:
        self.unresolved_attempts[qid] = self.unresolved_attempts.get(qid, 0) + 1

    def record_accepted_unknown(self, qid: str) -> None:
        self.accepted_unknown.add(qid)

    def reset_for_variables(self, variables: Iterable[str], questions=QUESTIONS) -> None:
        vs = set(variables)
        for q in questions:
            if vs & set(q.affects):
                self.unresolved_attempts.pop(q.id, None)
                self.accepted_unknown.discard(q.id)

    def is_exhausted(self, qid: str) -> bool:
        return self.unresolved_attempts.get(qid, 0) > config.MAX_CLARIFICATIONS

    def is_clarification(self, qid: str) -> bool:
        return self.unresolved_attempts.get(qid, 0) > 0

    def to_dict(self) -> dict:
        return {"asked": dict(self.asked), "unresolved_attempts": dict(self.unresolved_attempts),
                "accepted_unknown": sorted(self.accepted_unknown)}


@dataclass(frozen=True)
class Selection:
    question: Question
    target_rule: str
    target_tier: int
    missing_variables: tuple
    is_clarification: bool
    purpose: str = "resolve"  # "resolve" a pending rule, or "collect" information a rule asks for

    def to_dict(self) -> dict:
        if self.purpose == "collect":
            why = (f"rule {self.target_rule} has triggered and the approved rule says to also ask about "
                   f"{', '.join(self.missing_variables)}; this never changes the tier")
        else:
            why = (f"rule {self.target_rule} ({tiers.label(self.target_tier)}) is pending on "
                   f"{', '.join(self.missing_variables)}; this is the highest-value unanswered "
                   f"question that can resolve it")
        return {
            "question_id": self.question.id,
            "target_rule": self.target_rule,
            "target_tier": self.target_tier,
            "target_tier_label": tiers.label(self.target_tier),
            "missing_variables": list(self.missing_variables),
            "is_clarification": self.is_clarification,
            "purpose": self.purpose,
            "why": why,
        }


def _precedence(rule_id: str) -> int:
    return MESSAGE_PRECEDENCE.index(rule_id) if rule_id in MESSAGE_PRECEDENCE else 99


def _candidates(state: PatientState, history: QuestionHistory, questions=QUESTIONS):
    """(order, question, unknown variables it would ask about) for every askable question."""
    for order, q in enumerate(questions):
        if history.is_exhausted(q.id) or q.id in history.accepted_unknown:
            continue
        if q.relevant_when is not None and q.relevant_when.evaluate(state) != Tri.TRUE:
            continue
        unknown_here = {v for v in presented_variables(q, state) if state.get(v) == Tri.UNKNOWN}
        if unknown_here:
            yield order, q, unknown_here


def reachable_variables(state: PatientState, history: QuestionHistory, questions=QUESTIONS) -> set:
    reachable = set()
    for _, _, unknown_here in _candidates(state, history, questions):
        reachable |= unknown_here
    return reachable


def unaskable_rules(blocking: List[RuleResult], state: PatientState, history: QuestionHistory,
                    questions=QUESTIONS) -> List[RuleResult]:
    """Blocking rules that no remaining question can help resolve (handed to G4).

    A rule is also handed to G4 when one of the global safety (G1) variables it
    depends on can no longer be asked: if, after clarification, it is still
    not known whether the person is awake, answering and able to swallow, the
    emergency default applies at once instead of after further questions.
    """
    reachable = reachable_variables(state, history, questions)
    return [r for r in blocking
            if not (r.missing & reachable) or ((r.missing & set(G1_VARIABLES)) - reachable)]


def select_question(blocking: List[RuleResult], state: PatientState, history: QuestionHistory,
                    questions=QUESTIONS) -> Optional[Selection]:
    best = None
    best_key = None
    for order, q, unknown_here in _candidates(state, history, questions):
        targets = [r for r in blocking if r.missing & unknown_here]
        if not targets:
            continue
        top = max(targets, key=lambda r: (r.tier, -_precedence(r.rule_id)))
        key = (top.tier, q.safety_critical, q.priority, -order)
        if best_key is None or key > best_key:
            best_key = key
            best = Selection(q, top.rule_id, top.tier, tuple(sorted(top.missing & unknown_here)),
                             history.is_clarification(q.id))
    return best


def select_collect(rule_ids: List[str], state: PatientState, history: QuestionHistory,
                   questions=QUESTIONS) -> Optional[Selection]:
    """A question for information a triggered rule says to collect ("Also ask ...").

    Each such question is asked at most once; "not sure" is accepted as it is,
    because these answers never change a tier.
    """
    for rid in sorted(rule_ids, key=_precedence):
        rule = RULES_BY_ID[rid]
        wanted = {v for v in rule.collect if state.get(v) == Tri.UNKNOWN}
        if not wanted:
            continue
        best, best_key = None, None
        for order, q in enumerate(questions):
            if history.asked.get(q.id, 0) > 0:
                continue
            if q.relevant_when is not None and q.relevant_when.evaluate(state) != Tri.TRUE:
                continue
            here = {v for v in presented_variables(q, state) if state.get(v) == Tri.UNKNOWN} & wanted
            if not here:
                continue
            key = (q.priority, -order)
            if best_key is None or key > best_key:
                best_key = key
                best = Selection(q, rid, rule.tier, tuple(sorted(here)), False, purpose="collect")
        if best is not None:
            return best
    return None
