"""How far the answers behind an outcome can be relied on.

Computed alongside the three-valued logic, never inside it. The truth of a rule and how much the answers behind
it can be trusted are separate questions: nothing here changes a classification.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shalamar_paediatrics.rules.logic import TRUE, Condition, Facts, Sources

if TYPE_CHECKING:
    from shalamar_paediatrics.rules.engine import Engine

# A confidence, and the signs that lowered it.
Score = tuple[float, list[str]]


class Confidence:
    """The confidence in any condition, given one check's answers and how each was obtained."""

    def __init__(self, engine: Engine, facts: Facts, sources: Sources) -> None:
        self.engine, self.facts, self.sources = engine, facts, sources
        self.levels = engine.confidence_map

    def of(self, cond: Condition) -> Score:
        """Confidence in a condition, with the signs that weakened it.

        min() for AND, max() for OR. That is a conservative bound rather than a probability - it never
        claims more confidence than its weakest necessary input - and it avoids asserting the independence
        that multiplying would require."""
        if not self.sources or not isinstance(cond, str | dict):
            return 1.0, []
        if isinstance(cond, str):
            return self._sign(cond)
        if "is" in cond:
            return self._sign(cond["is"])
        if "ref" in cond:
            return self._derived(cond["ref"])
        if "not" in cond:
            return self.of(cond["not"])
        if "any_of" in cond:
            # Only the branches that actually hold justify the conclusion.
            return max((self.of(c) for c in self._holding(cond["any_of"]) or cond["any_of"]), key=lambda s: s[0])
        if "all_of" in cond:
            return _together([self.of(c) for c in cond["all_of"]])
        if "at_least" in cond:
            scored = sorted((self.of(c) for c in self._holding(cond["of"])), key=lambda s: s[0], reverse=True)
            used = scored[: cond["at_least"]]
            return _together(used) if used else (1.0, [])
        return next((self._sign(cond[op][0]) for op in ("gt", "gte", "lt", "lte") if op in cond), (1.0, []))

    def _holding(self, conditions: list[Condition]) -> list[Condition]:
        return [c for c in conditions if self.engine.evaluate(c, self.facts) == TRUE]

    def _sign(self, name: str) -> Score:
        if name in self.engine.derived:
            return self._derived(name)
        score = self._answer(name)
        return score, [name] if score < self.levels.get("low_threshold", 0.0) else []

    def _answer(self, name: str) -> float:
        """How far one answer can be relied on, given how it was obtained."""
        usual = self.levels.get("default", 1.0)
        source = self.sources.get(name)
        if source is None:
            return usual
        if source == "asked":
            source = f"asked_{self.engine.signs.get(name, {}).get('reportable', 'parent')}"
        return self.levels.get(source, usual)

    def _derived(self, name: str) -> Score:
        spec = self.engine.derived[name]
        if "age_thresholds" in spec:
            # An age-banded threshold rests on both the measurement and the age.
            return _together([self._sign(spec["from"]), self._sign("age_months")])
        return self.of(spec)


def _together(scores: list[Score]) -> Score:
    """Everything that is needed: as sure as the least sure of them."""
    return min(score for score, _ in scores), [sign for _, weak in scores for sign in weak]
