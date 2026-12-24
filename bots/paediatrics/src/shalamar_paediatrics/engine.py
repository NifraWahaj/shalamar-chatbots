"""
IMCI triage engine.

Reads its knowledge/imci_rules.yaml (bots/paediatrics) and classifies a child from a set of facts.

The engine deliberately holds no clinical knowledge of its own. Everything clinical lives in the YAML, so a clinician can review the
rules without reading Python.

Three-valued logic
------------------
Every condition evaluates to TRUE, FALSE or UNKNOWN. UNKNOWN is what makes
this different from an ordinary rules engine, and it is the point of the
project: a parent over WhatsApp will not always be able to answer. When a
severe rule cannot be ruled out, the engine escalates rather than falling
through to a safer-looking classification.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

import yaml

from shalamar_paediatrics.paths import KNOWLEDGE

TRUE, FALSE, UNKNOWN = "TRUE", "FALSE", "UNKNOWN"

# Most severe first. Used for both ordering and comparison.
SEVERITY = ["pink", "yellow", "green"]

RULES_PATH = KNOWLEDGE / "imci_rules.yaml"


def worse(a: str, b: str) -> str:
    """Return whichever colour is more severe."""
    return a if SEVERITY.index(a) <= SEVERITY.index(b) else b


@dataclass
class Finding:
    """One classification the engine arrived at, and why."""

    module: str
    name: str
    colour: str
    certain: bool
    reason: str
    # How far the answers behind this finding can be relied on. 1.0 when no
    # sources were supplied, so callers that do not track them are unaffected.
    confidence: float = 1.0
    # Which signs dragged the confidence down, worst first.
    weak_signs: list = field(default_factory=list)
    # True when an emergency is open only because its questions are not asked yet, so it
    # shows as "seen today" (see `_unruled_colour`).
    capped: bool = False


@dataclass
class Result:
    colour: str
    tier: str
    action: str
    findings: list[Finding] = field(default_factory=list)
    escalated: bool = False
    unanswered: list[str] = field(default_factory=list)


def _app_version() -> str:
    try:
        return metadata.version("shalamar-triage")
    except metadata.PackageNotFoundError:
        return "dev"


# Raised by hand when the code, not the rulebook, changes what is asked or how an answer is read.
CODE_VERSION = 1
# In the rulebook, but no part of what a family is asked or how it is judged.
_NOT_ASKED = {"picture", "video", "means", "note", "source"}


def _questions_version(rules: dict) -> str:
    """A fingerprint of what a check asks and how its answers are judged. A check that was started
    with another one is started again after an update (Conversation._questions_changed); a change to
    anything else in the rulebook leaves it to carry on."""

    def asked(part):
        if isinstance(part, dict):
            return {str(k): asked(v) for k, v in part.items() if k not in _NOT_ASKED}
        return [asked(v) for v in part] if isinstance(part, list) else part

    parts = {k: asked(rules.get(k)) for k in ("harm_check", "signs", "derived", "modules", "immunisation")}
    written = json.dumps([CODE_VERSION, parts], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(written.encode()).hexdigest()[:12]


class Engine:
    def __init__(self, rules_path: Path = RULES_PATH):
        raw = Path(rules_path).read_bytes()
        self.rules = yaml.safe_load(raw.decode("utf-8"))
        # Stamped on every outcome (assessment.rules_version), so an outcome can always be traced
        # to the rules it was decided under, and a later rule change shows as a difference.
        self.version = f"{_app_version()}+{hashlib.sha256(raw).hexdigest()[:8]}"
        self.questions_version = _questions_version(self.rules)
        self.signs = self.rules["signs"]
        self.derived = self.rules.get("derived", {})
        self.tiers = self.rules["tiers"]
        self.modules = self.rules["modules"]
        self.confidence_map = self.rules.get("confidence", {})

    # -- confidence ------------------------------------------------------
    # Computed alongside the three-valued logic, never inside it. The truth
    # of a rule and how much the answers behind it can be trusted are
    # separate questions, and keeping them separate means the classification
    # behaviour is exactly what it was before this existed.

    def fact_confidence(self, name: str, sources: dict) -> float:
        """How far one answer can be relied on, given how it was obtained."""
        c = self.confidence_map
        if not sources:
            return 1.0
        source = sources.get(name)
        if source is None:
            return c.get("default", 1.0)
        if source == "asked":
            reportable = self.signs.get(name, {}).get("reportable", "parent")
            return c.get(f"asked_{reportable}", c.get("default", 1.0))
        return c.get(source, c.get("default", 1.0))

    def confidence_of(self, cond, facts: dict, sources: dict) -> tuple[float, list]:
        """Confidence in a condition, with the signs that weakened it.

        min() for AND, max() for OR. That is a conservative bound rather
        than a probability - it never claims more confidence than its
        weakest necessary input - and it avoids asserting the independence
        that multiplying would require.
        """
        if not sources:
            return 1.0, []

        if isinstance(cond, str):
            return self._sign_confidence(cond, facts, sources)

        if not isinstance(cond, dict):
            return 1.0, []

        if "always" in cond:
            return 1.0, []

        if "is" in cond:
            return self._sign_confidence(cond["is"], facts, sources)

        if "ref" in cond:
            return self._derived_confidence(cond["ref"], facts, sources)

        if "not" in cond:
            return self.confidence_of(cond["not"], facts, sources)

        if "any_of" in cond:
            # Only the branches that actually hold justify the conclusion.
            holding = [c for c in cond["any_of"] if self.evaluate(c, facts) == TRUE]
            considered = holding or cond["any_of"]
            scored = [self.confidence_of(c, facts, sources) for c in considered]
            best = max(scored, key=lambda pair: pair[0])
            return best

        if "all_of" in cond:
            scored = [self.confidence_of(c, facts, sources) for c in cond["all_of"]]
            worst = min(scored, key=lambda pair: pair[0])
            weak = [w for _, ws in scored for w in ws]
            return worst[0], weak

        if "at_least" in cond:
            need = cond["at_least"]
            holding = [c for c in cond["of"] if self.evaluate(c, facts) == TRUE]
            scored = sorted(
                (self.confidence_of(c, facts, sources) for c in holding), key=lambda pair: pair[0], reverse=True
            )
            used = scored[:need]
            if not used:
                return 1.0, []
            weak = [w for _, ws in used for w in ws]
            return used[-1][0], weak

        for op in ("gt", "gte", "lt", "lte"):
            if op in cond:
                return self._sign_confidence(cond[op][0], facts, sources)

        return 1.0, []

    def _sign_confidence(self, name: str, facts: dict, sources: dict) -> tuple[float, list]:
        if name in self.derived:
            return self._derived_confidence(name, facts, sources)
        score = self.fact_confidence(name, sources)
        weak = [name] if score < self.confidence_map.get("low_threshold", 0.0) else []
        return score, weak

    def _derived_confidence(self, name: str, facts: dict, sources: dict) -> tuple[float, list]:
        spec = self.derived[name]
        if "age_thresholds" in spec:
            # An age-banded threshold rests on both the measurement and the age.
            parts = [
                self._sign_confidence(spec["from"], facts, sources),
                self._sign_confidence("age_months", facts, sources),
            ]
            worst = min(parts, key=lambda pair: pair[0])
            return worst[0], [w for _, ws in parts for w in ws]
        return self.confidence_of(spec, facts, sources)

    # -- condition evaluation ------------------------------------------

    def evaluate(self, cond, facts: dict) -> str:
        """Evaluate a condition from the YAML against known facts."""
        if isinstance(cond, str):
            return self._sign(cond, facts)

        if not isinstance(cond, dict):
            raise ValueError(f"malformed condition: {cond!r}")

        if "always" in cond:
            return TRUE if cond["always"] else FALSE

        if "is" in cond:
            return self._sign(cond["is"], facts)

        if "ref" in cond:
            return self._derived(cond["ref"], facts)

        if "not" in cond:
            inner = self.evaluate(cond["not"], facts)
            return {TRUE: FALSE, FALSE: TRUE, UNKNOWN: UNKNOWN}[inner]

        if "any_of" in cond:
            values = [self.evaluate(c, facts) for c in cond["any_of"]]
            if TRUE in values:
                return TRUE
            return UNKNOWN if UNKNOWN in values else FALSE

        if "all_of" in cond:
            values = [self.evaluate(c, facts) for c in cond["all_of"]]
            if FALSE in values:
                return FALSE
            return UNKNOWN if UNKNOWN in values else TRUE

        if "at_least" in cond:
            need = cond["at_least"]
            values = [self.evaluate(c, facts) for c in cond["of"]]
            confirmed = values.count(TRUE)
            possible = confirmed + values.count(UNKNOWN)
            if confirmed >= need:
                return TRUE
            return UNKNOWN if possible >= need else FALSE

        for op in ("gt", "gte", "lt", "lte"):
            if op in cond:
                sign, threshold = cond[op]
                if sign not in facts:
                    return UNKNOWN
                value = facts[sign]
                if value is None:
                    return FALSE if self._absent_if_unknown(sign) else UNKNOWN
                comparisons = {
                    "gt": value > threshold,
                    "gte": value >= threshold,
                    "lt": value < threshold,
                    "lte": value <= threshold,
                }
                return TRUE if comparisons[op] else FALSE

        raise ValueError(f"unknown condition type: {cond!r}")

    def _sign(self, name: str, facts: dict) -> str:
        """Truth of a plain sign. Absent from facts means unknown."""
        if name in self.derived:
            return self._derived(name, facts)
        if name not in facts:
            if self.signs.get(name, {}).get("asked") is False:
                return FALSE  # never asked: false unless the parent's words opened it
            return UNKNOWN  # not asked yet - so it will be
        if facts[name] is None:
            return FALSE if self._absent_if_unknown(name) else UNKNOWN
        return TRUE if facts[name] else FALSE

    def _absent_if_unknown(self, name: str) -> bool:
        """A measurement the family may simply not be able to take - a
        thermometer reading - is treated as not meeting a threshold once
        they have said they cannot take it, rather than as possibly meeting
        it. Before it is asked it is unknown, so it does get asked. Only
        signs that say so in the rulebook; every other unknown stays unknown."""
        return self.signs.get(name, {}).get("if_unknown") == "absent"

    def _derived(self, name: str, facts: dict) -> str:
        spec = self.derived[name]

        # Age-banded numeric threshold, e.g. fast breathing.
        if "age_thresholds" in spec:
            value = facts.get(spec["from"])
            age = facts.get("age_months")
            if value is None or age is None:
                return UNKNOWN
            for band in spec["age_thresholds"]:
                if band["age_from"] <= age < band["age_to"]:
                    return TRUE if value >= band["at_least"] else FALSE
            return UNKNOWN  # age outside every band

        # Otherwise the spec is itself a condition.
        return self.evaluate(spec, facts)

    # -- classification -------------------------------------------------

    def action_of(self, name: str) -> str | None:
        for module in self.modules:
            for c in module["classifications"]:
                if c["name"] == name:
                    return c.get("action")
        return None

    def _not_sure_as_yes(self, facts: dict) -> dict:
        """The answers with every "not sure" read as a yes. Questions not asked yet stay unknown."""
        return {
            name: True if value is None and self.signs.get(name, {}).get("type") == "bool" else value
            for name, value in facts.items()
            if value is not None or not self._absent_if_unknown(name)
        }

    def unsure_emergency(self, facts: dict) -> bool:
        """Whether a "not sure" already given would make this an emergency if it were a yes.
        The parent has answered, so nothing asked later can rule it out."""
        if None not in facts.values():
            return False
        as_yes = self._not_sure_as_yes(facts)
        return any(
            c["colour"] == "pink" and self.evaluate(c["when"], as_yes) == TRUE
            for module in self.modules
            if not module.get("gated_by") or facts.get(module["gated_by"], False) is not False
            for c in module["classifications"]
        )

    def _unruled_colour(self, module: dict, classification: dict, as_yes: dict) -> tuple[str, bool]:
        """What an outcome that could not be ruled out counts as. An emergency stays one when a
        "not sure" leaves it open, and for a general danger sign always. When only questions
        not asked yet leave it open, it shows as seen today until they are answered."""
        colour = classification["colour"]
        if colour != "pink" or module["id"] == "danger_signs" or self.evaluate(classification["when"], as_yes) == TRUE:
            return colour, False
        return "yellow", True

    def classify(self, facts: dict, sources: dict | None = None) -> Result:
        """`sources` maps sign -> how it was obtained. Omit it and every
        confidence is 1.0, so existing callers behave exactly as before."""
        sources = sources or {}
        as_yes = self._not_sure_as_yes(facts)
        findings: list[Finding] = []
        escalated = False

        for module in self.modules:
            gate = module.get("gated_by")
            # An area applies when its opening question was answered yes - or
            # "not sure", since then it may. Never asked (or no) and it does not.
            if gate and (gate not in facts or facts[gate] is False):
                continue

            # Walk classifications most-severe-first. Anything UNKNOWN
            # along the way is a severe outcome we could not rule out.
            unruled: list[dict] = []
            for classification in module["classifications"]:
                verdict = self.evaluate(classification["when"], facts)

                if verdict == UNKNOWN:
                    unruled.append(classification)
                    continue

                if verdict == TRUE:
                    unruled = [
                        u for u in unruled if SEVERITY.index(u["colour"]) < SEVERITY.index(classification["colour"])
                    ]
                    if unruled:
                        # Safety policy: cannot rule out something worse,
                        # so report the worse one and say why.
                        severe = unruled[0]
                        conf, weak = self.confidence_of(severe["when"], facts, sources)
                        shown, capped = self._unruled_colour(module, severe, as_yes)
                        findings.append(
                            Finding(
                                module=module["id"],
                                name=severe["name"],
                                colour=worse(shown, classification["colour"]),
                                capped=capped,
                                certain=False,
                                reason=(
                                    f"Could not rule out {severe['name']}; would otherwise be {classification['name']}"
                                ),
                                confidence=conf,
                                weak_signs=weak,
                            )
                        )
                        escalated = True
                    else:
                        conf, weak = self.confidence_of(classification["when"], facts, sources)
                        findings.append(
                            Finding(
                                module=module["id"],
                                name=classification["name"],
                                colour=classification["colour"],
                                certain=True,
                                reason="rule matched",
                                confidence=conf,
                                weak_signs=weak,
                            )
                        )
                    break
            else:
                # No classification came out TRUE. If something severe was
                # left unresolved, escalate on it.
                if unruled:
                    severe = min(unruled, key=lambda u: SEVERITY.index(u["colour"]))
                    conf, weak = self.confidence_of(severe["when"], facts, sources)
                    shown, capped = self._unruled_colour(module, severe, as_yes)
                    findings.append(
                        Finding(
                            module=module["id"],
                            name=severe["name"],
                            colour=shown,
                            capped=capped,
                            certain=False,
                            reason=f"Could not rule out {severe['name']}",
                            confidence=conf,
                            weak_signs=weak,
                        )
                    )
                    escalated = True

        colour = "green"
        for finding in findings:
            colour = worse(colour, finding.colour)

        tier = self.tiers[colour]
        action = tier["action"]
        own = {self.action_of(f.name) for f in findings if f.colour == colour and not f.capped}
        if len(own) == 1 and None not in own:
            action = own.pop()
        return Result(
            colour=colour,
            tier=tier["id"],
            action=action,
            findings=findings,
            escalated=escalated,
            unanswered=[s for s in self.signs if s not in facts],
        )
