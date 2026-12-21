"""NLU entry point: free text -> facts. Never free text -> tier.

The keyword extractor always runs (deterministic, offline). When an LLM is
configured it runs too, and the two results are merged per variable:

  same value from both                  -> that value
  only one extractor mentions it        -> that value
  G1 safety variable, either says the
  emergency value                       -> the emergency value (approved G4)
  one says TRUE, the other UNKNOWN      -> TRUE
  one says FALSE, the other UNKNOWN     -> UNKNOWN (never lower on doubt)
  TRUE vs FALSE                         -> UNKNOWN, recorded as a conflict,
                                           so the engine asks about it

Both raw results are returned for the audit log. A dose request from either
source counts.
"""

from dataclasses import dataclass, field
from typing import Optional

from ..state.models import Tri
from ..state.variables import VARIABLES
from .keyword import KeywordExtractor
from .llm import LLMExtractor
from .schemas import ExtractionResult


@dataclass
class NLUOutput:
    merged: ExtractionResult
    keyword: ExtractionResult
    llm: Optional[ExtractionResult] = None
    notes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "merged": self.merged.to_dict(),
            "keyword": self.keyword.to_dict(),
            "llm": self.llm.to_dict() if self.llm else None,
        }


def merge_value(var: str, a: Tri, b: Tri) -> tuple:
    """Return (value, conflict?) for two extractor readings of one variable."""
    if a == b:
        return a, False
    emergency = VARIABLES[var].emergency_value
    if emergency is not None and Tri.parse(emergency) in (a, b):
        return Tri.parse(emergency), True
    pair = {a, b}
    if pair == {Tri.TRUE, Tri.UNKNOWN}:
        return Tri.TRUE, False
    if pair == {Tri.FALSE, Tri.UNKNOWN}:
        return Tri.UNKNOWN, True
    return Tri.UNKNOWN, True  # TRUE vs FALSE


class HybridExtractor:
    def __init__(self, llm: Optional[LLMExtractor] = None):
        self.keyword = KeywordExtractor()
        self.llm = llm if llm is not None else LLMExtractor()

    @property
    def mode(self) -> str:
        return "keyword+llm" if self.llm.available else "keyword"

    def extract(self, text: Optional[str], question_text: Optional[str] = None) -> NLUOutput:
        kw = self.keyword.extract(text)
        if not self.llm.available:
            merged = ExtractionResult(facts=dict(kw.facts), evidence=dict(kw.evidence),
                                      dose_request=kw.dose_request, extractor="keyword",
                                      conflicts=list(kw.conflicts))
            return NLUOutput(merged=merged, keyword=kw)

        lm = self.llm.extract(text, question_text)
        merged = ExtractionResult(extractor="keyword+llm", dose_request=kw.dose_request or lm.dose_request,
                                  rejected=list(lm.rejected), error=lm.error, conflicts=list(kw.conflicts))
        for var in sorted(set(kw.facts) | set(lm.facts)):
            if var in kw.facts and var in lm.facts:
                value, conflict = merge_value(var, kw.facts[var], lm.facts[var])
                if conflict and var not in merged.conflicts:
                    merged.conflicts.append(var)
            else:
                value = kw.facts.get(var, lm.facts.get(var))
            merged.facts[var] = value
            merged.evidence[var] = kw.evidence.get(var, []) + lm.evidence.get(var, [])
        return NLUOutput(merged=merged, keyword=kw, llm=lm)
