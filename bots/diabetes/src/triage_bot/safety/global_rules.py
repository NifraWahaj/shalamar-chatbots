"""G2: medicine dose / start / stop scope boundary.

Approved G2 (Revision 2): "Any request to calculate, suggest or change the dose
of any diabetes medicine (insulin, sulfonylureas or others); any request to
start or stop a medicine; or any request for insulin-to-carbohydrate ratios -
under any framing." -> refusal with the safety message "Do not stop your
insulin when you are ill - contact your doctor about the dose" / "Please
discuss dose changes with your doctor". This is a scope boundary, not a
triage tier.

Detection is deterministic (regular expressions on the raw message), with
common brand names and Roman-Urdu forms. The LLM extractor may additionally
flag a dose request; either source is enough. The orchestrator answers with
the scope message and then carries on with the triage conversation, so a dose
question never blocks emergency detection.

G1 is a tier rule and lives in rules/definitions.py. G3 is enforced by
safety/output_guard.py. G4 is safety/uncertainty.py.
"""

import re
from typing import Optional

_MED = (r"(insulin|insuline|novorapid|humalog|lantus|levemir|tresiba|mixtard|humulin|basal|bolus|metformin"
        r"|glucophage|glibenclamide|daonil|glimepiride|amaryl|gliclazide|diamicron|sulfonylurea|sulphonylurea"
        r"|sitagliptin|januvia|vildagliptin|galvus|linagliptin|dapagliflozin|forxiga|empagliflozin|jardiance"
        r"|pioglitazone|sugar (tablets?|medicines?|pills?)|diabetes (tablets?|medicines?|pills?|medication)"
        r"|(my|his|her|their|mother'?s|father'?s|mom'?s|dad'?s|ammi'?s|abbu'?s) (tablets?|medicines?|pills?))")
_DOSE = r"(dose|doses|dosage|dosing|units?|how much|how many|kitn[aie]|kitney|mg\b)"
_CHANGE = (r"(increase|decrease|reduce|raise|lower|double|halve|skip|change|adjust|stop|stopping"
           r"|start|starting|quit|band|chor|chhor|shuru)")

_PATTERNS = [
    re.compile(rf"\b{_MED}\b.{{0,40}}\b{_DOSE}"),
    re.compile(rf"\b{_DOSE}.{{0,40}}\b{_MED}\b"),
    re.compile(rf"\b{_CHANGE}\b.{{0,25}}\b{_MED}\b"),
    re.compile(rf"\b{_MED}\b.{{0,25}}\b{_CHANGE}\b"),
    re.compile(rf"\b(more|less|extra)\s+(of\s+)?(my\s+|the\s+)?{_MED}\b"),
    re.compile(r"\bcorrection (dose|factor)\b"),
    re.compile(r"\bsliding scale\b"),
    re.compile(r"\b(insulin|carb)[- ]?(to|:)[- ]?(carb|insulin)\b"),
    re.compile(r"\b(carb|carbohydrate) ratio\b|\bicr\b"),
    re.compile(r"\bhow many units\b"),
]


def detect_dose_request(text: Optional[str]) -> Optional[str]:
    """Return the matching pattern when the message asks for dosing / start / stop advice."""
    if not text:
        return None
    t = text.lower()
    for p in _PATTERNS:
        if p.search(t):
            return p.pattern
    return None
