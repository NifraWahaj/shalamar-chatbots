"""How new information enters the patient state.

A Fact is one (variable, value) pair plus where it came from. There are two
kinds of source:

  answer  - the patient answered a structured question (button / checkbox).
            always applied, including an explicit "I'm not sure" (UNKNOWN).
  nlu     - facts extracted from free text.
            TRUE / FALSE are applied (latest explicit statement wins).
            UNKNOWN is an "uncertain mention": it re-opens a FALSE value so the
            engine asks about it again, but it never downgrades a TRUE value.

A blood glucose reading arrives separately (apply_reading); it comes only from
the deterministic parser in readings/glucose.py, never from a language model.

Every change is written to the state's history with the previous value, so a
contradiction ("no vomiting" ... later "I vomited twice") is preserved in the
audit trail rather than overwritten silently.
"""

from dataclasses import dataclass
from typing import Iterable, List, Optional

from .models import GlucoseReading, PatientState, StateChange, Tri


@dataclass(frozen=True)
class Fact:
    variable: str
    value: Tri
    kind: str  # "answer" or "nlu"
    source: str  # human-readable origin, e.g. "answer:safety_gate"

    def to_dict(self) -> dict:
        return {"variable": self.variable, "value": self.value.value, "kind": self.kind, "source": self.source}


def apply_facts(state: PatientState, facts: Iterable[Fact], turn: int) -> List[StateChange]:
    changes: List[StateChange] = []
    for f in facts:
        current = state.get(f.variable)
        if f.kind == "nlu" and f.value == Tri.UNKNOWN and current == Tri.TRUE:
            # an uncertain mention never lowers a confirmed symptom
            continue
        ch = state.set(f.variable, f.value, source=f.source, turn=turn)
        if ch is not None:
            changes.append(ch)
    return changes


def apply_reading(state: PatientState, reading: Optional[GlucoseReading], source: str, turn: int) -> List[StateChange]:
    """Record a glucose reading (or 'no reading available' when reading is None)."""
    changes = state.set_glucose(reading, source=source, turn=turn)
    state.glucose_pending = None
    ch = state.set("glucose_unit_unclear", Tri.FALSE, source=source, turn=turn)
    if ch:
        changes.append(ch)
    return changes
