"""What the NLU layer is allowed to return.

The NLU layer returns FACTS: {variable: true | false | unknown}. It has no
field for a tier, a rule, a diagnosis or advice, and validate_facts() drops
anything outside the variable registry, or any variable only the
deterministic reading parser may set (the dropped keys are kept in `rejected`
so the audit log shows them).
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..state.models import Tri
from ..state.variables import NLU_VARIABLES


@dataclass
class ExtractionResult:
    facts: Dict[str, Tri] = field(default_factory=dict)
    evidence: Dict[str, List[str]] = field(default_factory=dict)  # variable -> matched text
    dose_request: bool = False
    extractor: str = ""
    rejected: List[str] = field(default_factory=list)  # keys / values refused by validation
    conflicts: List[str] = field(default_factory=list)  # variables set to UNKNOWN due to disagreement
    error: Optional[str] = None  # e.g. LLM timeout; the extractor failed closed

    def to_dict(self) -> dict:
        return {
            "extractor": self.extractor,
            "facts": {k: v.value for k, v in self.facts.items()},
            "evidence": self.evidence,
            "dose_request": self.dose_request,
            "rejected": self.rejected,
            "conflicts": self.conflicts,
            "error": self.error,
        }


def validate_facts(raw: Dict[str, object]) -> Tuple[Dict[str, Tri], List[str]]:
    facts: Dict[str, Tri] = {}
    rejected: List[str] = []
    for k, v in (raw or {}).items():
        if k not in NLU_VARIABLES:
            rejected.append(f"{k}={v!r}")
            continue
        try:
            facts[k] = Tri.parse(v)
        except ValueError:
            rejected.append(f"{k}={v!r}")
    return facts, rejected
