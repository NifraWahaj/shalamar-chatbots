"""
The outcome as the family sees it: the result message in the agreed order
(format_result, personal_result), and the booklet's home-care and return advice.
"""

from __future__ import annotations

from typing import Any

from shalamar.replies import Reply
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.rules.engine import Engine, Finding, Result
from shalamar_paediatrics.rules.logic import TRUE, Facts, Rules
from shalamar_paediatrics.words import say


def _vaccines_due(block: Rules, age_months: float | None) -> list[Rules]:
    """The schedule entries a child of this age should already have had."""
    if age_months is None:
        return []
    return [d for d in block.get("schedule", []) if d["age_months"] <= age_months]


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _emergency_result(engine: Engine, name: str | None, why: list[str], extra: list[str] | None = None) -> Reply:
    """An emergency told at once (the parent's own words, an injury or poisoning, the harm check,
    a breathing count too low), in the same agreed layout as an emergency the questions find:
    the child's name, what to do, why, the contacts with the map pin, on the way, and the
    liability line. Before the child is named it says "your child"."""
    block = engine.rules["result"]
    data: dict[str, Any] = {
        "colour": "pink",
        "header": block["headline"]["pink"].format(name=name) if name else say("result.unnamed.headline"),
        "emoji": block.get("emoji", {}).get("pink", ""),
        "todo": [block["todo"]["pink"].format(name=name) if name else say("result.unnamed.todo"), *(extra or [])],
        "why": None,  # families are not told why; the case records it for staff
        "action": engine.tiers["pink"]["action"],
        "on_the_way": {
            "heading": block["on_the_way"]["heading"],
            "steps": [s.format(name=name) for s in block["on_the_way"]["steps"]]
            if name
            else [say("result.unnamed.keep_warm")],
        },
        "footer": block["footer"],
        "reasons": [],
        "escalated": False,
        "emergency": True,
    }
    if block.get("location"):
        data["location"] = dict(block["location"])
    return Reply("result", data=data)


def not_covered(engine: Engine, facts: Facts, result: Result) -> bool:
    """Home care only because nothing the guideline asks about was present:
    no danger sign, and every main symptom answered no."""
    if result.colour != "green" or "not_covered" not in engine.rules:
        return False
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    # A never-asked area (measles, travel) the parent's words did not open counts as no.
    return all(facts.get(g, False if engine.signs[g].get("asked") is False else None) is False for g in gates)


_HEADERS = {
    "pink": "Go to Shalamar emergency now",
    "yellow": "Your child should be seen at Shalamar OPD today",
    "green": "You can care for your child at home",
}


def format_result(result: Result, engine: Engine, facts: Facts | None = None) -> dict[str, Any]:
    """The outcome as data, for the family's message and the record.

    `reasons` names classifications - pneumonia, some dehydration. Shown to a family that is naming a
    condition, which is diagnosing, and the assistant is explicitly not meant to do that, so it stays in the
    result for the record and for clinical review, and the renderers do not show it. `notes` is what a family
    may see: it says which check was shaky without naming anything."""
    low = engine.confidence_map.get("low_threshold", 0.0)
    shown = [f for f in result.findings if f.colour != "green" or result.colour == "green"]
    reasons = [_reason(f, low) for f in shown]
    # For the family, "cautious on purpose" only when the result itself rests
    # on something that could not be ruled out - not when an unrelated
    # question was left unasked. The notes stay in the record for staff.
    deciding = [f for f in result.findings if f.colour == result.colour]
    return {
        "colour": result.colour,
        "header": _HEADERS[result.colour],
        "action": result.action,
        "reasons": reasons,
        "notes": [r["confidence_note"] for r in reasons if r["confidence_note"]],
        "escalated": result.escalated,
        "cautious": bool(deciding) and not any(f.certain for f in deciding),
        "home_care": home_care(result, engine, facts),
        **return_advice(result, engine),
    }


def _reason(finding: Finding, low: float) -> dict[str, Any]:
    note = ""
    if finding.confidence < low and finding.weak_signs:
        readable = " and ".join(w.replace("_", " ") for w in finding.weak_signs)
        note = (
            f"This rests on {readable}, which asks you to check something "
            f"yourself. If you were unsure, it is worth checking again."
        )
    return {
        "name": finding.name.replace("_", " ").lower(),
        "certain": finding.certain,
        "detail": "" if finding.certain else finding.reason,
        "confidence": round(finding.confidence, 2),
        "low_confidence": finding.confidence < low,
        "confidence_note": note,
    }


def home_care(
    result: Result, engine: Engine, facts: Facts | None = None, *, any_outcome: bool = True
) -> dict[str, Any] | None:
    """Steps from the booklet a parent can do at home (Plan A, a safe remedy
    for the throat, drying the ear), for the classifications found. Not with
    an emergency: that family is told to go now. `any_outcome=False` leaves out
    the steps given with every result (feeding by age), for a caller that gives its own."""
    if result.colour == "pink":
        return None
    block = engine.rules.get("home_care", {})
    names = {f.name for f in result.findings if f.certain}
    steps: list[str] = []
    for key, entry in block.get("by_classification", {}).items():
        every = bool(entry.get("any_outcome"))
        fits = any_outcome if every else bool(names.intersection(entry.get("classifications", [key])))
        if fits and _entry_applies(entry, names, engine, facts or {}):
            steps += _steps_at(entry["steps"], (facts or {}).get("age_months"))
    return {"heading": block.get("heading", ""), "steps": steps} if steps else None


def _entry_applies(entry: Rules, names: set[str], engine: Engine, facts: Facts) -> bool:
    if entry.get("when") and engine.evaluate(entry["when"], facts) != TRUE:
        return False
    # Feeding advice that another step would contradict (`not_with`), or that only fits
    # alongside one (`only_with`).
    if names.intersection(entry.get("not_with", [])):
        return False
    return not entry.get("only_with") or bool(names.intersection(entry["only_with"]))


def _steps_at(steps: list[str | Rules], age: float | None) -> list[str]:
    """The steps for a child of this age. A step can be for younger (`under_months`) or older
    (`from_months`) children only; with no age on record the younger child's step is given."""
    given = []
    for step in steps:
        if isinstance(step, str):
            given.append(step)
            continue
        young, old = step.get("under_months"), step.get("from_months")
        too_old = age is not None and young is not None and age >= young
        too_young = old is not None and (age is None or age < old)
        if not too_old and not too_young:
            given.append(step["text"])
    return given


def personal_result(
    data: dict[str, Any], result: Result, engine: Engine, facts: Facts, name: str | None
) -> dict[str, Any]:
    """The result in the agreed order (rulebook `result`): the child's name in the headline,
    what to do, the steps until seen or at home, when to go to emergency at once, one
    timing line, the contacts, and that this is triage, not a diagnosis."""
    block = engine.rules.get("result")
    if not block or not name:
        return data
    colour = result.colour
    data["emoji"] = block.get("emoji", {}).get(colour, "")
    if colour in ("pink", "yellow") and block.get("location"):
        data["location"] = dict(block["location"])
    data["footer"] = block["footer"]
    # Families are not told why: staff see the reasons on the case.
    data["why"] = None
    if colour == "pink":
        return {**data, **_go_now(block, name)}
    if not data.get("not_covered"):
        data["header"] = block["headline"][colour].format(name=name)
        if colour == "green":
            data["action"] = engine.tiers["yellow"]["action"]  # the contacts, as for seen today
    if colour == "yellow":
        data["home_care"] = _until_seen(block, result, engine, facts, name)
    elif data.get("home_care"):
        data["home_care"]["heading"] = block["care_heading"]["green"]
    if data.get("advice"):
        has = block.get("already_has", {})
        signs = [s for s in data["advice"]["signs"] if not (s in has and engine.evaluate(has[s], facts) == TRUE)]
        data["advice"] = {"heading": block["come_at_once"].format(name=name), "signs": signs} if signs else None
    follow = data.get("follow_up")
    if follow and follow.get("lines"):
        # One timing line: the booklet's check-up day if it gives one, else the 72 hours.
        booked = return_advice(result, engine, name)["follow_up"]["lines"][1:]
        follow["lines"] = [" ".join(booked) if booked else block["timing"].format(name=name)]
    return data


def _go_now(block: Rules, name: str) -> dict[str, Any]:
    """An emergency: what to do, and what to do on the way."""
    way = block["on_the_way"]
    return {
        "header": block["headline"]["pink"].format(name=name),
        "todo": [block["todo"]["pink"].format(name=name)],
        "on_the_way": {"heading": way["heading"], "steps": [s.format(name=name) for s in way["steps"]]},
        "go_now": block.get("go_now", ""),
    }


def _until_seen(block: Rules, result: Result, engine: Engine, facts: Facts, name: str) -> dict[str, Any] | None:
    """What to do until the child is seen today: for any child of this age, then for what was found."""
    age = facts.get("age_months")
    general = [
        s["text"].format(name=name)
        for s in block.get("until_seen", [])
        if age is None or s.get("from_months", 0) <= age < s.get("under_months", 10_000)
    ]
    specific = (home_care(result, engine, facts, any_outcome=False) or {}).get("steps", [])
    steps = general + [s for s in specific if s not in general]
    return {"heading": block["care_heading"]["yellow"], "steps": steps} if steps else None


def return_advice(result: Result, engine: Engine, name: str | None = None) -> dict[str, Any]:
    """What should bring the family back, and when.

    Not given with an immediate referral: a family being told to go to
    hospital now does not also need a list of reasons to come back later.
    Everyone else gets the warning signs, plus a follow-up interval where
    the guideline specifies one for their classification.
    """
    if result.colour == "pink":
        return {"advice": None, "follow_up": None}

    block = engine.rules.get("return_advice", {})
    immediately = block.get("immediately", {})
    # The booklet's list for any sick child, then the lines it gives only
    # for a cough or for diarrhoea, when the child has that problem.
    signs = list(immediately.get("signs", []))
    modules = {f.module for f in result.findings}
    for module, extra in immediately.get("by_module", {}).items():
        if module in modules:
            signs += [x for x in extra if x not in signs]
    advice = {"heading": immediately.get("heading", ""), "signs": signs} if signs else None

    # Shalamar's 72 hours, then any planned check-up the booklet gives
    # (a day-14 anaemia check is still told, though the chatbot itself
    # checks in within 72 hours).
    who = name or say("child.unnamed")
    lines = [block["no_better"]] if block.get("no_better") else []
    for days in checkin_plan.planned_visits(engine, result):
        if days > 3:
            lines.append(block["check_up_later"].format(name=who, days=days))
        else:
            lines.append(block["check_up_soon"].format(name=who, days=checkin_plan.days_text(days)))
    follow_up = {"lines": lines} if lines else None

    return {"advice": advice, "follow_up": follow_up}
