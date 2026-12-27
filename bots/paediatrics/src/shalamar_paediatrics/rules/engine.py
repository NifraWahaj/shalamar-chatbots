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
import operator
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from shalamar import lines
from shalamar_paediatrics.paths import KNOWLEDGE, LANGUAGES
from shalamar_paediatrics.rules.confidence import Confidence
from shalamar_paediatrics.rules.logic import FALSE, TRUE, UNKNOWN, Condition, Facts, Rules, Sources

# A condition's comparisons, as the YAML writes them.
_COMPARISONS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le}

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
    weak_signs: list[str] = field(default_factory=list)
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


def _questions_version(rules: Rules) -> str:
    """A fingerprint of what a check asks and how its answers are judged. A check that was started
    with another one is started again after an update (conversation/steps/resume.py); a change to
    anything else in the rulebook leaves it to carry on."""

    def asked(part: Any) -> Any:
        if isinstance(part, dict):
            return {str(k): asked(v) for k, v in part.items() if k not in _NOT_ASKED}
        return [asked(v) for v in part] if isinstance(part, list) else part

    parts = {k: asked(rules.get(k)) for k in ("harm_check", "signs", "derived", "modules", "immunisation")}
    written = json.dumps([CODE_VERSION, parts], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(written.encode()).hexdigest()[:12]


def rulebook(rules_path: Path = RULES_PATH) -> Rules:
    """The rulebook, its words (`!line`) from this chatbot's catalogue (languages/lines.yaml)."""
    rules: Rules = lines.load(Path(rules_path).read_text(encoding="utf-8"), LANGUAGES)
    return rules


class Engine:
    def __init__(self, rules_path: Path = RULES_PATH) -> None:
        # The rulebook names its words by id (`!line`); they are in this chatbot's catalogue.
        raw = Path(rules_path).read_bytes() + (LANGUAGES / lines.FILE).read_bytes()
        self.rules: Rules = rulebook(rules_path)
        # Stamped on every outcome (assessment.rules_version), so an outcome can always be traced
        # to the rules it was decided under, and a later rule change shows as a difference.
        self.version = f"{_app_version()}+{hashlib.sha256(raw).hexdigest()[:8]}"
        self.questions_version = _questions_version(self.rules)
        self.signs: Rules = self.rules["signs"]
        self.derived: Rules = self.rules.get("derived", {})
        self.tiers: Rules = self.rules["tiers"]
        self.modules: list[Rules] = self.rules["modules"]
        self.confidence_map: dict[str, float] = self.rules.get("confidence", {})

    # -- condition evaluation ------------------------------------------

    def evaluate(self, cond: Condition, facts: Facts) -> str:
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
            return {TRUE: FALSE, FALSE: TRUE, UNKNOWN: UNKNOWN}[self.evaluate(cond["not"], facts)]
        if "any_of" in cond:
            values = [self.evaluate(c, facts) for c in cond["any_of"]]
            return next((v for v in (TRUE, UNKNOWN) if v in values), FALSE)
        if "all_of" in cond:
            values = [self.evaluate(c, facts) for c in cond["all_of"]]
            return next((v for v in (FALSE, UNKNOWN) if v in values), TRUE)
        if "at_least" in cond:
            values = [self.evaluate(c, facts) for c in cond["of"]]
            confirmed = values.count(TRUE)
            if confirmed >= cond["at_least"]:
                return TRUE
            return UNKNOWN if confirmed + values.count(UNKNOWN) >= cond["at_least"] else FALSE
        for op, holds in _COMPARISONS.items():
            if op in cond:
                sign, threshold = cond[op]
                if sign not in facts:
                    return UNKNOWN
                if facts[sign] is None:
                    return FALSE if self._absent_if_unknown(sign) else UNKNOWN
                return TRUE if holds(facts[sign], threshold) else FALSE

        raise ValueError(f"unknown condition type: {cond!r}")

    def _sign(self, name: str, facts: Facts) -> str:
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
        return bool(self.signs.get(name, {}).get("if_unknown") == "absent")

    def _derived(self, name: str, facts: Facts) -> str:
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
                    action: str | None = c.get("action")
                    return action
        return None

    def _not_sure_as_yes(self, facts: Facts) -> Facts:
        """The answers with every "not sure" read as a yes. Questions not asked yet stay unknown."""
        return {
            name: True if value is None and self.signs.get(name, {}).get("type") == "bool" else value
            for name, value in facts.items()
            if value is not None or not self._absent_if_unknown(name)
        }

    def unsure_emergency(self, facts: Facts) -> bool:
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

    def _unruled_colour(self, module: Rules, classification: Rules, as_yes: Facts) -> tuple[str, bool]:
        """What an outcome that could not be ruled out counts as. An emergency stays one when a
        "not sure" leaves it open, and for a general danger sign always. When only questions
        not asked yet leave it open, it shows as seen today until they are answered."""
        colour = classification["colour"]
        if colour != "pink" or module["id"] == "danger_signs" or self.evaluate(classification["when"], as_yes) == TRUE:
            return colour, False
        return "yellow", True

    def classify(self, facts: Facts, sources: Sources | None = None) -> Result:
        """`sources` maps sign -> how it was obtained. Omit it and every
        confidence is 1.0, so existing callers behave exactly as before."""
        confidence = Confidence(self, facts, sources or {})
        as_yes = self._not_sure_as_yes(facts)
        judged = [self._judge(m, facts, as_yes, confidence) for m in self.modules if self._applies(m, facts)]
        findings = [f for f in judged if f is not None]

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
            escalated=any(not f.certain for f in findings),
            unanswered=[s for s in self.signs if s not in facts],
        )

    def _applies(self, module: Rules, facts: Facts) -> bool:
        """An area applies when its opening question was answered yes - or "not sure", since then it
        may. Never asked (or no) and it does not."""
        gate = module.get("gated_by")
        return not gate or facts.get(gate, False) is not False

    def _judge(self, module: Rules, facts: Facts, as_yes: Facts, confidence: Confidence) -> Finding | None:
        """The area's outcome. Its classifications are walked most-severe-first to the first that is
        TRUE; anything UNKNOWN along the way is a severe outcome that could not be ruled out.

        Safety policy: something worse that cannot be ruled out is reported instead, with why."""
        unruled: list[Rules] = []
        matched: Rules | None = None
        for classification in module["classifications"]:
            verdict = self.evaluate(classification["when"], facts)
            if verdict == UNKNOWN:
                unruled.append(classification)
            elif verdict == TRUE:
                matched = classification
                break
        if matched is not None:
            unruled = [u for u in unruled if SEVERITY.index(u["colour"]) < SEVERITY.index(matched["colour"])]
            if not unruled:
                return self._finding(module, matched, confidence, matched["colour"], "rule matched", certain=True)
        elif not unruled:
            return None
        severe = unruled[0] if matched else min(unruled, key=lambda u: SEVERITY.index(u["colour"]))
        colour, capped = self._unruled_colour(module, severe, as_yes)
        reason = f"Could not rule out {severe['name']}"
        if matched:
            colour = worse(colour, matched["colour"])
            reason += f"; would otherwise be {matched['name']}"
        return self._finding(module, severe, confidence, colour, reason, capped=capped)

    @staticmethod
    def _finding(
        module: Rules,
        classification: Rules,
        confidence: Confidence,
        colour: str,
        reason: str,
        *,
        certain: bool = False,
        capped: bool = False,
    ) -> Finding:
        score, weak = confidence.of(classification["when"])
        return Finding(module["id"], classification["name"], colour, certain, reason, score, weak, capped)
