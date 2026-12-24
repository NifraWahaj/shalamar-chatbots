"""When to check back on a child and what to ask, from the rulebook (`checkins:`), and how urgent the
answers are. Sending the check-ins is follow_up/checkins.py."""

from __future__ import annotations

from typing import Any

from shalamar_paediatrics.rules.engine import Engine, Result

URGENCY = {"green": 0, "yellow": 1, "pink": 2}


def plan(engine: Engine, result: Result) -> tuple[int, list[dict[str, Any]]] | None:
    """(days until the check-in, questions) for this outcome, or None."""
    block = engine.rules.get("checkins")
    if not block or result.colour == "pink":
        return None
    by = block.get("by_classification", {})
    days, questions, seen = [], [], set()
    for finding in result.findings:
        entry = by.get(finding.name)
        if entry is None:
            continue
        if entry.get("days"):
            days.append(entry["days"])
        for q in entry.get("questions", []):
            if q["key"] not in seen:
                seen.add(q["key"])
                questions.append(q)
    if not days:
        # The booklet gives no follow-up time for this outcome: 72 hours.
        days = [block["default"]["days"]]
    if not questions:
        questions = list(block["default"]["questions"])
    # The earliest time listed for the child's problems (IMNCI p.29), but
    # within Shalamar's 72 hours.
    return min(min(days), block.get("max_days", 3)), list(block.get("general", [])) + questions


def planned_visits(engine: Engine, result: Result) -> list[int]:
    """Days of the booklet's planned check-ups (visit: always) for this
    outcome - told to the family even if the child is better."""
    if result.colour == "pink":
        return []
    by = engine.rules.get("checkins", {}).get("by_classification", {})
    return sorted({by[f.name]["days"] for f in result.findings if by.get(f.name, {}).get("visit") == "always"})


def days_text(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"


def score(questions: list[dict[str, Any]], answers: dict[str, Any]) -> str:
    """The urgency the answers point to. Not sure counts as not improved: seen today, or what
    the question says (`if_unsure`: a danger sign's is emergency). A check-in never lowers
    urgency below home care."""
    level = "green"
    for q in questions:
        if q["key"] not in answers:
            continue
        a = answers[q["key"]]
        if a is None:
            got = q.get("if_unsure", "yellow")
        else:
            improved = (a is True and q["improved_if"] == "yes") or (a is False and q["improved_if"] == "no")
            got = "green" if improved else q["if_not"]
        if URGENCY[got] > URGENCY[level]:
            level = got
    return level
