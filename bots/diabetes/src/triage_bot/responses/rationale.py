""""Why this decision?" - a traceable explanation of the one triage decision.

Built only from what the engine already decided (TriageOutcome) and the patient
state. Nothing here decides anything. For each rule involved it shows:

  - its role: the rule that decided, a rule at the same level whose check is
    added to the same visit, or a lower-level rule that was outranked (only
    its self-care advice is kept)
  - the approved rule id (clickable in the UI -> /rules#<id>) and the engine
    band that implements it
  - the patient answers and the glucose reading that matched it, and those
    that ruled parts of it out, with the question each answer came from
  - the approved criteria, triage decision / escalation and chatbot action,
    word for word from the approved spreadsheet

Rule ids appear here by design: this is the transparency view the project
asked for. They never appear in the chat messages themselves (G3 guard).
"""

import re
from typing import List, Optional

from ..questions.definitions import QUESTIONS_BY_ID
from ..rules import tiers
from ..rules.approved import approved_rule
from ..rules.definitions import RULES_BY_ID
from ..rules.evaluator import RuleStatus
from ..state.models import PatientState, Tri
from ..state.variables import VARIABLES

ROLE_TEXT = {
    "decided": "Decided the outcome",
    "same_level": "Same level - its check is added to the same visit",
    "outranked": "Lower level - outranked; only its self-care advice is kept",
    "g4": "Applied under G4 (an answer stayed unclear)",
}


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("*", "")).strip()


def _source(state: PatientState, var: str) -> str:
    change = next((c for c in reversed(state.history) if c.variable == var), None)
    if change is None:
        return ""
    src = change.source
    if src.startswith("answer:"):
        q = QUESTIONS_BY_ID.get(src.split(":", 1)[1].split("(")[0])
        if q is None:
            return src
        paras = [p for p in q.text.split("\n\n") if "?" in p] or [q.text]
        return "your answer to: " + _plain(paras[0])
    if src.startswith("nlu") or src.startswith("parser"):
        return "your typed message"
    return ""


def _evidence(rule_id: str, state: PatientState) -> dict:
    present, absent = [], []
    for var in sorted(RULES_BY_ID[rule_id].criteria.variables()):
        value = state.get(var)
        if value == Tri.UNKNOWN:
            continue
        if var == "glucose_reading_available":
            item = {"what": "Blood glucose reading",
                    "answer": state.glucose.display() if state.glucose else "no reading available",
                    "from": _source(state, "glucose_reading") or _source(state, var)}
            (present if state.glucose else absent).append(item)
            continue
        item = {"what": VARIABLES[var].description, "answer": "yes" if value == Tri.TRUE else "no",
                "from": _source(state, var)}
        (present if value == Tri.TRUE else absent).append(item)
    return {"present": present, "absent": absent}


def _rule_entry(rule_id: str, role: str, state: PatientState, status: str) -> dict:
    r = RULES_BY_ID[rule_id]
    approved = approved_rule(r.source_rule) or {}
    return {
        "rule_id": r.source_rule,
        "engine_rule": rule_id,
        "role": role,
        "role_text": ROLE_TEXT[role],
        "level": tiers.label(r.tier),
        "status": status,
        "band": r.approved_criteria,
        "timeframe": r.timeframe,
        "interpretation": r.interpretation,
        "scenario": approved.get("scenario", ""),
        "approved_criteria": approved.get("criteria", ""),
        "approved_decision": approved.get("decision", ""),
        "approved_action": approved.get("action", ""),
        "evidence": _evidence(rule_id, state),
        "link": f"/rules#{r.source_rule}",
    }


def build(outcome, state: PatientState) -> Optional[dict]:
    if outcome.kind not in ("decision", "no_matching_rule"):
        return None
    ruled_out = [{"rule_id": RULES_BY_ID[k].source_rule, "engine_rule": k, "link": f"/rules#{RULES_BY_ID[k].source_rule}"}
                 for k, v in outcome.results.items()
                 if RULES_BY_ID[k].tier == tiers.EMERGENCY and v.status != RuleStatus.TRIGGERED]
    glucose = None
    if state.glucose is not None:
        glucose = {"reading": state.glucose.display(), "entered": state.glucose.raw, "unit": state.glucose.unit,
                   "outside_meter_range": state.glucose.out_of_meter_range}
    elif state.get("glucose_reading_available") == Tri.FALSE:
        glucose = {"reading": "no reading available (no meter, could not check, or unit unknown)"}

    if outcome.kind == "no_matching_rule":
        return {"level": tiers.label(0), "headline": "No approved rule matched", "rules": [],
                "why_level": "None of the approved rules matched your answers, so no triage level was set. "
                             "The emergency rules were checked and ruled out.",
                "ruled_out_emergency": ruled_out, "glucose": glucose, "uncertainty": None}

    primary = outcome.primary_rule
    via_g4 = bool(outcome.via and outcome.via.startswith("G4"))
    rules: List[dict] = []
    if via_g4 and primary not in outcome.triggered:
        rules.append(_rule_entry(primary, "g4", state, "could not be settled - applied by G4"))
    for rid in outcome.reported:
        if rid == primary and not via_g4:
            role = "decided"
        elif RULES_BY_ID[rid].tier >= (outcome.tier or 0):
            role = "decided" if rid == primary else "same_level"
        else:
            role = "outranked"
        rules.append(_rule_entry(rid, role, state, "matched your answers"))

    if via_g4:
        g4 = approved_rule("G4") or {}
        why = (f"{tiers.label(outcome.tier)} was chosen because an answer stayed unclear after asking again. "
               f"Approved rule G4: \"{_plain(g4.get('action', 'default to the higher-urgency tier'))}\"")
        rules.append({"rule_id": "G4", "engine_rule": "G4", "role": "g4", "role_text": ROLE_TEXT["g4"],
                      "level": "default to the higher-urgency tier", "status": "applied",
                      "band": "", "timeframe": "", "interpretation": "",
                      "scenario": g4.get("scenario", ""), "approved_criteria": g4.get("criteria", ""),
                      "approved_decision": g4.get("decision", ""), "approved_action": g4.get("action", ""),
                      "evidence": {"present": [], "absent": []}, "link": "/rules#G4"})
    else:
        n = len(outcome.reported)
        lower = [r for r in rules if r["role"] == "outranked"]
        why = (f"{tiers.label(outcome.tier)} is the highest level among the {n} rule"
               f"{'s' if n != 1 else ''} your answers matched, so it is the one decision. ")
        if lower:
            why += ("Lower-level rules (" + ", ".join(r["rule_id"] for r in lower)
                    + ") do not add a separate outcome; only their self-care advice is kept.")
    return {
        "level": tiers.label(outcome.tier),
        "headline": _plain(_headline(primary)),
        "why_level": why,
        "rules": rules,
        "ruled_out_emergency": ruled_out if outcome.tier != tiers.EMERGENCY else [],
        "glucose": glucose,
        "uncertainty": outcome.uncertainty.detail if outcome.uncertainty else None,
    }


def _headline(rule_id: str) -> str:
    from . import templates as T
    if RULES_BY_ID[rule_id].tier == tiers.EMERGENCY:
        return T.EMERGENCY_HEAD
    return T.CARDS[rule_id].head
