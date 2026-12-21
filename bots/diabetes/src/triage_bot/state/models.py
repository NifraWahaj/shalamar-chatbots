"""Tri-state values, the blood glucose reading and the structured patient state.

UNKNOWN means "not yet established". It is never the same as FALSE. To make
that impossible to get wrong by accident, Tri refuses to be used as a boolean:
`if state.get("vomiting"):` raises instead of silently treating UNKNOWN as
falsy. Code must compare explicitly against Tri.TRUE / Tri.FALSE.

The blood glucose reading is the only numeric fact. It is kept as a
GlucoseReading next to the tri-state values, always normalised to mg/dL, and
recorded in the same change history as every other fact.
"""

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .variables import VARIABLES


class Tri(str, Enum):
    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"

    def __bool__(self):  # pragma: no cover - the raise is the behaviour
        raise TypeError("Tri values cannot be used as booleans; compare with Tri.TRUE / Tri.FALSE")

    @classmethod
    def parse(cls, value) -> "Tri":
        if isinstance(value, Tri):
            return value
        if value is True:
            return cls.TRUE
        if value is False:
            return cls.FALSE
        if value is None:
            return cls.UNKNOWN
        text = str(value).strip().lower()
        if text in ("true", "yes"):
            return cls.TRUE
        if text in ("false", "no"):
            return cls.FALSE
        if text in ("unknown", "not sure", "unsure"):
            return cls.UNKNOWN
        raise ValueError(f"cannot interpret {value!r} as TRUE/FALSE/UNKNOWN")


@dataclass(frozen=True)
class GlucoseReading:
    """One blood glucose reading, normalised to mg/dL.

    kind   "value" a number was given
           "HI"    the meter shows HI (above its measuring range)
           "LO"    the meter shows LO (below its measuring range)
    mg_dl  the value in mg/dL (None for HI / LO)
    unit   the unit the patient used ("mg/dL" or "mmol/L"), None for HI / LO
    raw    exactly what the patient typed or tapped
    out_of_meter_range  a number outside what home meters display; it is
           placed in the HI or LO band rather than discarded (G4)
    """

    kind: str
    mg_dl: Optional[float] = None
    unit: Optional[str] = None
    raw: str = ""
    entered_value: Optional[float] = None
    out_of_meter_range: bool = False

    def comparable(self) -> float:
        """Value used for threshold comparisons. HI sorts above, LO below, every threshold."""
        if self.kind == "HI":
            return float("inf")
        if self.kind == "LO":
            return float("-inf")
        return float(self.mg_dl)

    def display(self) -> str:
        if self.kind == "HI":
            return "HI"
        if self.kind == "LO":
            return "LO"
        if self.unit == "mmol/L":
            return f"{self.entered_value:g} mmol/L (about {round(self.mg_dl)} mg/dL)"
        return f"{round(self.mg_dl)} mg/dL"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> Optional["GlucoseReading"]:
        if not d:
            return None
        return cls(**{k: d.get(k) for k in ("kind", "mg_dl", "unit", "raw", "entered_value",
                                              "out_of_meter_range") if k in d})


@dataclass
class StateChange:
    variable: str
    previous: object  # Tri, or a GlucoseReading display string for "glucose_reading"
    new: object
    source: str  # e.g. "answer:safety_gate" or "nlu:keyword"
    turn: int

    def to_dict(self) -> dict:
        def v(x):
            return x.value if isinstance(x, Tri) else x
        return {
            "variable": self.variable,
            "previous": v(self.previous),
            "new": v(self.new),
            "source": self.source,
            "turn": self.turn,
        }


@dataclass
class PatientState:
    """Current value of every clinical variable, the glucose reading and the full change history."""

    values: Dict[str, Tri] = field(default_factory=lambda: {v: Tri.UNKNOWN for v in VARIABLES})
    history: List[StateChange] = field(default_factory=list)
    glucose: Optional[GlucoseReading] = None
    # a number typed without a unit that could be mg/dL or mmol/L; kept until
    # the patient says which (questions: glucose_unit)
    glucose_pending: Optional[dict] = None

    def get(self, variable: str) -> Tri:
        if variable not in self.values:
            raise KeyError(f"unknown clinical variable: {variable}")
        return self.values[variable]

    def set(self, variable: str, value, source: str, turn: int = 0) -> Optional[StateChange]:
        """Set a value and record the change. Returns None when nothing changed."""
        new = Tri.parse(value)
        old = self.get(variable)
        if old == new:
            return None
        self.values[variable] = new
        change = StateChange(variable, old, new, source, turn)
        self.history.append(change)
        return change

    def set_glucose(self, reading: Optional[GlucoseReading], source: str, turn: int = 0) -> List[StateChange]:
        """Record a reading (or clear it). Also sets glucose_reading_available."""
        changes: List[StateChange] = []
        old = self.glucose
        if old != reading:
            self.glucose = reading
            ch = StateChange("glucose_reading", old.display() if old else "none",
                             reading.display() if reading else "none", source, turn)
            self.history.append(ch)
            changes.append(ch)
        avail = self.set("glucose_reading_available", Tri.TRUE if reading else Tri.FALSE, source, turn)
        if avail:
            changes.append(avail)
        return changes

    def known(self) -> Dict[str, str]:
        out = {k: v.value for k, v in self.values.items() if v != Tri.UNKNOWN}
        if self.glucose:
            out["glucose_reading"] = self.glucose.display()
        return out

    def snapshot(self) -> Dict[str, str]:
        out = {k: v.value for k, v in self.values.items()}
        out["glucose_reading"] = self.glucose.display() if self.glucose else None
        return out

    def serialise(self) -> dict:
        """Everything needed to rebuild the state (used by the database layer)."""
        out = {k: v.value for k, v in self.values.items()}
        out["_glucose"] = self.glucose.to_dict() if self.glucose else None
        out["_glucose_pending"] = self.glucose_pending
        return out

    @classmethod
    def from_values(cls, glucose: Optional[GlucoseReading] = None, **values) -> "PatientState":
        """Build a state for tests and demos: PatientState.from_values(shaking=True)."""
        s = cls()
        for k, v in values.items():
            s.set(k, v, source="fixture")
        if glucose is not None:
            s.set_glucose(glucose, source="fixture")
        s.history.clear()
        return s
