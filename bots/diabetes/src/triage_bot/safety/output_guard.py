"""G3 output guard. Every patient-facing message passes through here last.

Approved G3: "Never assert or imply a diagnosis. Say instead that these
symptoms can be serious and need action, and give the tier's instruction."
Approved G2 (enforced here as a second line of defence): never calculate,
suggest or change the dose of any diabetes medicine.

Blocks:
  diagnosis        stated ("you have diabetes", "you are hypoglycaemic") and
                   implied ("this is DKA", "sounds like a hypo", "signs of DKA")
  medicine_dosing  "take 4 units", "10 mg of glimepiride", "increase your insulin",
                   "stop your metformin", insulin-to-carb ratios
  internal         rule ids (A3, B2 ...), tier labels, rule statuses, state dumps

Clinician-approved numbers ARE allowed in patient text since Revision 2
(15 g of sugar, 150 ml, 70 mg/dL, urine ketones 2+ ...), and so is echoing the
patient's own meter reading back to them.

If anything is detected the whole message is replaced with a safe template.
The replacement and the violations are written to the audit log.
"""

import re
from dataclasses import dataclass, field
from typing import List, Tuple

_COND = (r"(type\s*[12]\s+)?(diabetes|dka|diabetic ketoacidosis|ketoacidosis|hhs|hyperosmolar\w*"
         r"|hypoglyc(a)?emia|hyperglyc(a)?emia|a hypo\b|low blood sugar|high blood sugar|an? infection"
         r"|diabetic foot|gangrene|ischa?emia|sepsis|cellulitis|an? ulcer)")
_MEDS = (r"(insulin|metformin|glucophage|glibenclamide|glimepiride|gliclazide|sulfonylurea|sitagliptin|januvia"
         r"|vildagliptin|galvus|dapagliflozin|forxiga|empagliflozin|jardiance|pioglitazone|lantus|novorapid"
         r"|humalog|mixtard|tablets?|medicines?|medication|dose)")

# (category, pattern, case_sensitive)
_CHECKS: List[Tuple[str, re.Pattern, bool]] = [
    ("diagnosis", re.compile(rf"\byou(?:'ve| have| has| are having| are suffering from| have got)\s+{_COND}"), False),
    ("diagnosis", re.compile(r"\byou(?:'re| are)\s+(?:a\s+)?(diabetic|hypoglyc(a)?emic|hyperglyc(a)?emic|in dka)\b"),
     False),
    ("diagnosis", re.compile(rf"\b(this|it|that) (is|'s|looks like|sounds like|seems like|could be|might be"
                             rf"|may be|is probably|is likely) (definitely |clearly |probably |likely )?{_COND}"),
     False),
    ("diagnosis", re.compile(rf"\b(sounds|looks|seems) like {_COND}"), False),
    ("diagnosis", re.compile(rf"\b(signs?|symptoms?) of {_COND}"), False),
    ("diagnosis", re.compile(rf"\b(likely|probable|possible|suspected) {_COND}"), False),
    ("diagnosis", re.compile(r"\b(i|we) (can )?(confirm|diagnose)\b"), False),
    ("medicine_dosing", re.compile(r"\b\d+(\.\d+)?\s*(units?|iu)\b"), False),
    ("medicine_dosing", re.compile(r"\b\d+(\.\d+)?\s*mg\b(?!\s*/\s*dl)"), False),
    # "do not stop your insulin" is the approved G2 safety message, so a
    # negated verb is allowed; an instruction to change a medicine is not
    ("medicine_dosing", re.compile(rf"(?<!not )(?<!n't )(?<!never )\b(increase|decrease|reduce|raise|lower|double"
                                   rf"|halve|skip|adjust|change|stop|start)\s+(your|the|his|her|their)\s+{_MEDS}"),
     False),
    ("medicine_dosing", re.compile(r"\b(insulin|carb)[- ]to[- ](carb|insulin) ratio\s+(is|of)\b"), False),
    ("medicine_dosing", re.compile(rf"\btake\s+\d+(\.\d+)?\s*(units?|iu|mg|tablets?|pills?)\b"), False),
    # rule ids are matched upper case only so ordinary words are not caught
    ("internal", re.compile(r"\b[ABCDG][1-4](-[A-Z0-9]+)?\b"), True),
    ("internal", re.compile(r"\btier\s*[123]\b|\btier 2-urgent\b"), False),
    ("internal", re.compile(r"\b(triggered|not_triggered|pending|not_applicable|reason_code|rule_id)\b"), False),
    ("internal", re.compile(r"\b[a-z_]+\s*=\s*(true|false|unknown)\b"), False),
    ("internal", re.compile(r"\b[a-z]+_[a-z_]+\s*:\s*(true|false|unknown)\b"), False),
]


@dataclass
class GuardResult:
    text: str
    violations: List[dict] = field(default_factory=list)

    @property
    def replaced(self) -> bool:
        return bool(self.violations)


def scan(text: str) -> List[dict]:
    found = []
    for category, pat, case_sensitive in _CHECKS:
        m = pat.search(text if case_sensitive else text.lower())
        if m:
            found.append({"category": category, "match": m.group(0)})
    return found


def guard(text: str, fallback: str) -> GuardResult:
    violations = scan(text)
    if violations:
        return GuardResult(text=fallback, violations=violations)
    return GuardResult(text=text)
