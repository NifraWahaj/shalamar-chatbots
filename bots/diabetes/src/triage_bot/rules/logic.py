"""Three-valued (Kleene) logic for rule conditions.

Rules are written as small expression trees instead of Python if/else so that
they are data: they can be printed, documented, tested and inspected in the
audit log.

  AnyOf(a, b)        TRUE if any child is TRUE, FALSE if all are FALSE, else UNKNOWN
  AllOf(a, b)        FALSE if any child is FALSE, TRUE if all are TRUE, else UNKNOWN
  Not(a)             swaps TRUE/FALSE, keeps UNKNOWN
  Glucose(op, n)     the blood glucose reading compared with a clinician threshold
  Gated(gate, x)     x is only sought when the gate holds (ketones)
  Possibly(x)        TRUE unless x is known FALSE (question relevance)

This is what gives the engine its central safety property: a rule is only
NOT_TRIGGERED when the known facts prove it cannot fire. An UNKNOWN input that
could still make it fire leaves it PENDING.

`unresolved(state)` returns the UNKNOWN variables that still matter for the
result. Branches already decided by known facts are pruned, so the question
selector never asks about something that cannot change the outcome.
"""

from typing import FrozenSet

from ..state.models import PatientState, Tri


class Expr:
    def evaluate(self, state: PatientState) -> Tri:
        raise NotImplementedError

    def variables(self) -> FrozenSet[str]:
        raise NotImplementedError

    def unresolved(self, state: PatientState) -> FrozenSet[str]:
        raise NotImplementedError

    def describe(self) -> str:
        raise NotImplementedError

    def __repr__(self):
        return self.describe()


class Var(Expr):
    def __init__(self, name: str):
        self.name = name

    def evaluate(self, state):
        return state.get(self.name)

    def variables(self):
        return frozenset([self.name])

    def unresolved(self, state):
        return frozenset([self.name]) if state.get(self.name) == Tri.UNKNOWN else frozenset()

    def describe(self):
        return self.name


class Not(Expr):
    def __init__(self, child: Expr):
        self.child = child

    def evaluate(self, state):
        v = self.child.evaluate(state)
        if v == Tri.TRUE:
            return Tri.FALSE
        if v == Tri.FALSE:
            return Tri.TRUE
        return Tri.UNKNOWN

    def variables(self):
        return self.child.variables()

    def unresolved(self, state):
        return self.child.unresolved(state)

    def describe(self):
        return f"NOT {self.child.describe()}"


class _Group(Expr):
    joiner = ""

    def __init__(self, *children: Expr):
        if not children:
            raise ValueError("empty group")
        self.children = tuple(children)

    def variables(self):
        out = frozenset()
        for c in self.children:
            out |= c.variables()
        return out

    def unresolved(self, state):
        if self.evaluate(state) != Tri.UNKNOWN:
            return frozenset()
        out = frozenset()
        for c in self.children:
            if c.evaluate(state) == Tri.UNKNOWN:
                out |= c.unresolved(state)
        return out

    def describe(self):
        inner = f" {self.joiner} ".join(c.describe() for c in self.children)
        return f"({inner})"


class AnyOf(_Group):
    joiner = "OR"

    def evaluate(self, state):
        vals = [c.evaluate(state) for c in self.children]
        if any(v == Tri.TRUE for v in vals):
            return Tri.TRUE
        if all(v == Tri.FALSE for v in vals):
            return Tri.FALSE
        return Tri.UNKNOWN


class AllOf(_Group):
    joiner = "AND"

    def evaluate(self, state):
        vals = [c.evaluate(state) for c in self.children]
        if any(v == Tri.FALSE for v in vals):
            return Tri.FALSE
        if all(v == Tri.TRUE for v in vals):
            return Tri.TRUE
        return Tri.UNKNOWN


def any_of(*names: str) -> AnyOf:
    return AnyOf(*[Var(n) for n in names])


_OPS = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


class Glucose(Expr):
    """Compare the blood glucose reading (mg/dL) with a clinician threshold.

      reading available, comparison holds      TRUE
      reading available, comparison fails      FALSE
      no reading available (no meter, cannot
      check, unit could not be established)    FALSE  - "no known reading in this band";
                                                        the approved no-meter routes
                                                        (A1 on symptoms, B1) apply instead
      not yet asked                            UNKNOWN - the engine asks for a reading

    A meter "HI" is above every threshold and "LO" below every threshold.
    """

    def __init__(self, op: str, threshold: float):
        if op not in _OPS:
            raise ValueError(op)
        self.op, self.threshold = op, threshold

    def evaluate(self, state):
        avail = state.get("glucose_reading_available")
        if avail == Tri.UNKNOWN:
            return Tri.UNKNOWN
        if avail == Tri.FALSE or state.glucose is None:
            return Tri.FALSE
        return Tri.TRUE if _OPS[self.op](state.glucose.comparable(), self.threshold) else Tri.FALSE

    def variables(self):
        return frozenset(["glucose_reading_available"])

    def unresolved(self, state):
        return frozenset(["glucose_reading_available"]) if self.evaluate(state) == Tri.UNKNOWN else frozenset()

    def describe(self):
        return f"glucose {self.op} {self.threshold:g} mg/dL"


class Gated(Expr):
    """An input that is only sought when a gate condition holds.

    Used where the clinician says to ask about something only for some
    patients (ketones: "Ask about ketones in type 1 diabetes, in SGLT2-inhibitor
    users, and in anyone who is unwell with glucose above 250 mg/dL").

      child TRUE                          TRUE   (a volunteered high reading always counts)
      child FALSE                         FALSE
      child UNKNOWN and gate FALSE        FALSE  (not collected, by design)
      child UNKNOWN and gate TRUE/UNKNOWN UNKNOWN

    unresolved(): while the gate is undecided, both the gate's unknowns and the
    child are returned, so the questions that decide the gate (registered with
    higher priority) are asked first, and the child question can still be asked
    if the gate cannot be decided (G4: never treat unknown as absent).
    """

    def __init__(self, gate: Expr, child: Expr):
        self.gate, self.child = gate, child

    def evaluate(self, state):
        c = self.child.evaluate(state)
        if c != Tri.UNKNOWN:
            return c
        return Tri.FALSE if self.gate.evaluate(state) == Tri.FALSE else Tri.UNKNOWN

    def variables(self):
        return self.gate.variables() | self.child.variables()

    def unresolved(self, state):
        if self.evaluate(state) != Tri.UNKNOWN:
            return frozenset()
        if self.gate.evaluate(state) == Tri.TRUE:
            return self.child.unresolved(state)
        return self.gate.unresolved(state) | self.child.unresolved(state)

    def describe(self):
        return f"[{self.child.describe()} sought only if {self.gate.describe()}]"


class Possibly(Expr):
    """TRUE when the child is TRUE or UNKNOWN; FALSE only when it is FALSE.

    Used for question relevance: "ask this unless we already know it does not apply".
    """

    def __init__(self, child: Expr):
        self.child = child

    def evaluate(self, state):
        return Tri.FALSE if self.child.evaluate(state) == Tri.FALSE else Tri.TRUE

    def variables(self):
        return self.child.variables()

    def unresolved(self, state):
        return frozenset()

    def describe(self):
        return f"POSSIBLY {self.child.describe()}"


class Always(Expr):
    """Constant TRUE, used for the global scenario that is always active."""

    def evaluate(self, state):
        return Tri.TRUE

    def variables(self):
        return frozenset()

    def unresolved(self, state):
        return frozenset()

    def describe(self):
        return "ALWAYS"
