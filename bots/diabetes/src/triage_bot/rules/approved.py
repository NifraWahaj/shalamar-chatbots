"""The approved clinical rules spreadsheet as data, for references and explanations.

approved_rev2.json is generated from docs/clinical_logic_approved_rev2.xlsx by
scripts/export_approved_rules.py. The engine never reads it: the executable
criteria are in definitions.py. This is only used to show the approved text
next to a decision (the "Why this decision?" view and /rules).
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

from .definitions import RULES
from .tiers import label

_PATH = Path(__file__).resolve().parent / "approved_rev2.json"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(_PATH.read_text())


def approved_rule(rule_id: str) -> Optional[dict]:
    return next((r for r in load()["rules"] if r["id"] == rule_id), None)


def implementation() -> Dict[str, list]:
    """Approved rule id -> the engine rules (bands) that implement it."""
    out: Dict[str, list] = {}
    for r in RULES:
        out.setdefault(r.source_rule, []).append({
            "engine_id": r.id, "level": label(r.tier), "band": r.approved_criteria, "timeframe": r.timeframe,
            "interpretation": r.interpretation, "criteria_as_code": r.criteria.describe(),
        })
    return out


def reference_document() -> dict:
    d = dict(load())
    d["implementation"] = implementation()
    d["not_tier_rules"] = {
        "G2": "safety/global_rules.py (scope boundary, refusal + safety message)",
        "G3": "safety/output_guard.py (every outgoing message is checked)",
        "G4": "safety/uncertainty.py (default to the higher-urgency tier)",
    }
    return d
