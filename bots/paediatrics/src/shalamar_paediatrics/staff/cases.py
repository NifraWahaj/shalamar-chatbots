"""
The checks for the staff pages, in the platform's shape (src/shalamar/cases.py): the list of them (case_list),
and one of them (case).

Read-only. Nothing here can change an assessment or a decision.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from shalamar_paediatrics.description import DESCRIPTION
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.guideline import BOOKLET, OUTCOME_OF, page_of
from shalamar_paediatrics.rules.logic import Facts, Sources
from shalamar_paediatrics.rules.story import TIER_PLAIN, answer_word, story
from shalamar_paediatrics.staff import case_chat
from shalamar_paediatrics.store import Child, PaediatricStore

# What the case list is given of a check (src/shalamar/cases.py, `cases`): values only; the
# platform writes the words, from this chatbot's description (steps_word, attention_reasons).
_STATE = {"active": "open", "complete": "finished", "abandoned": "stopped"}


CANNOT_GO_FOR = timedelta(hours=24)


def checkin_trouble(c: dict[str, Any] | None) -> str | None:
    """A check-in that needs a person: its reason's id (description.attention_reasons), or None."""
    if not c:
        return None
    if c["status"] == "staff_call":
        return "checkin_call"
    if c["status"] == "unanswered":
        return "checkin_unanswered"
    if c["status"] == "answered" and c.get("outcome") and c["outcome"] != "green":
        return "checkin_worse"
    return None


def case_list(
    store: PaediatricStore, engine: Engine, limit: int = 200, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Every check, newest first, as the platform's case list takes them: its own records only;
    where the family is, whether staff stopped it and when its messages were, the platform knows."""
    rows = store.latest_assessments(limit)
    now = now or datetime.now(UTC)
    ages: dict[str, int | None] = {}
    for r in rows:
        if r["child_id"] not in ages:
            child = store.get_child(r["child_id"])
            age = child.age_months() if child else None
            ages[r["child_id"]] = round(age) if age is not None else None
    # When a family said they cannot get to the emergency (recorded in the Audit Log).
    cannot_go = store.audit_last("cannot_attend", [f"{r['id']} pink" for r in rows])
    out = []
    for r in rows:
        today = todays_colour(engine, store, r["id"], r["colour"]) if r["state"] == "complete" else r["colour"]
        said = cannot_go.get(f"{r['id']} pink")
        recent = bool(said) and now - datetime.fromisoformat(said) < CANNOT_GO_FOR
        age = ages.get(r["child_id"])
        row = {
            "ref": r["id"],
            "patient": r["label"],
            "household": r["household_id"],
            "subject_ref": r["child_id"],
            "age_months": max(0, min(age, 240)) if age is not None else None,
            "steps": r["answers"],
            "attention": "cannot_go" if recent else checkin_trouble(_latest_checkin(store, r["id"])),
            "state": _STATE.get(r["state"], "open"),
            "outcome": OUTCOME_OF.get(r["colour"]),
            "differs_today": OUTCOME_OF.get(today or "") if today != r["colour"] else None,
            "not_covered": _not_covered(store, engine, r),
            "started_at": r["started_at"],
        }
        if r["completed_at"]:
            row["completed_at"] = r["completed_at"]
        out.append(row)
    return out


def todays_colour(engine: Engine, store: PaediatricStore, assessment_id: str, stored: str | None) -> str | None:
    """What today's rules would give a finished conversation's answers. Never shown as its
    outcome: every staff page shows the colour the family was told (`assessment.colour`, stamped
    with `rules_version`), which never changes. This is only for spotting a difference after a
    rule change ("Would differ today"), so a doctor can decide whether to phone the family.

    An emergency that came from outside the questions (emergency words, an injury: stored pink
    with no findings) stays an emergency: the answers alone would not show it.
    """
    if stored == "pink" and not store.findings(assessment_id):
        return "pink"
    rows = store.answers(assessment_id)
    facts = {r["name"]: json.loads(r["value"]) for r in rows}
    sources = {r["name"]: r["source"] for r in rows}
    return engine.classify(facts, sources).colour


def _latest_checkin(store: PaediatricStore, assessment_id: str) -> dict[str, Any] | None:
    """The newest check-in for a conversation, in brief, for the list."""
    found = store.checkins_for(assessment_id)
    if not found:
        return None
    c = found[-1]
    return {"status": c["status"], "due_at": c["due_at"], "outcome": c["outcome"], "note": c["note"]}


def _not_covered(store: PaediatricStore, engine: Engine, row: Any) -> bool:
    """Finished as home care only because nothing IMNCI checks was present."""
    if row["state"] != "complete" or row["colour"] != "green":
        return False
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    facts = store.facts(row["id"])
    return all(facts.get(g) is False for g in gates)


def case(engine: Engine, store: PaediatricStore, assessment_id: str) -> dict[str, Any] | None:
    """One check for its case page, in the platform's shape (src/shalamar/cases.py, `case`)."""
    a = store.assessment(assessment_id)
    if a is None:
        return None
    rows = _in_chart_order(engine, store.answers(assessment_id))
    facts = {r["name"]: json.loads(r["value"]) for r in rows}
    sources = {r["name"]: r["source"] for r in rows}
    result = engine.classify(facts, sources)
    finished = a["state"] == "complete"
    child = store.child_of(assessment_id)
    age = facts.get("age_months")
    return {
        "ref": assessment_id,
        "patient": child.label if child else "",
        "mr": child.emr_id if child else None,
        "age_months": round(age) if age is not None else None,
        "about": _about(child, facts.get("immunisation_up_to_date", "not asked")),
        "state": _STATE.get(a["state"], "open"),
        "started_at": a["started_at"],
        "rules_version": a["rules_version"],
        "answered": _answered(engine, rows, facts, _taken_back(store, assessment_id)),
        # A home-care finding counts only where nothing worse was found.
        "found": [
            {"result": f.name, "certain": f.certain}
            for f in result.findings
            if f.colour != "green" or result.colour == "green"
        ],
        **(_told(engine, facts, sources, a["colour"]) if finished else {"outcome": None}),
        "marks": case_chat.marks(engine, store, assessment_id, rows, facts),
        "checkins": [_checkin(c) for c in store.checkins_for(assessment_id)],
    }


def _about(child: Child | None, vaccines: Any) -> list[str]:
    """What is said beside the child: that no one registered them, and their vaccines."""
    registered = child is not None and child.source == "registered"
    said = {True: "vaccines up to date", False: "vaccines behind", None: "vaccines not sure"}
    return [*([] if registered else ["Not on record"]), *([said[vaccines]] if vaccines in said else [])]


def _told(engine: Engine, facts: Facts, sources: Sources, colour: str) -> dict[str, Any]:
    """The outcome the family was told, which never changes, and why, worked from the answers."""
    account = story(engine, facts, sources)
    told = account["text"] if account["colour"] == colour else TIER_PLAIN[colour]
    reasons = [_reason(r) for r in account["reasons"]]
    cautious = [_reason(r) for r in account["cautious"]]
    if not reasons and not cautious:
        reasons = [_NOTHING_FOUND] if colour == "green" else [_BY_THEIR_WORDS] if colour == "pink" else []
    return {"outcome": OUTCOME_OF.get(colour), "told": told, "reasons": reasons, "cautious": cautious}


_NOTHING_FOUND = {"title": "No signs requiring more than home care", "outcome": "home_care"}
# An emergency word, an injury or a poisoning, read before any question.
_BY_THEIR_WORDS = {
    "title": "The family's own words described an emergency",
    "text": "The outcome came from their message, not from an answer to a question.",
    "outcome": "emergency",
}


def _reason(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": r["title"],
        "text": r["text"],
        "outcome": OUTCOME_OF[r["colour"]],
        "where": f"{r['page']} · {r['clinical']}",
        "source": BOOKLET,
        "page": page_of(r["page"]),
    }


# Where each question is on the chart, area by area.
_PLACE = {sign: i for i, sign in enumerate(q for area in DESCRIPTION.path for q in area.questions)}


def _in_chart_order(engine: Engine, rows: list[Any]) -> list[Any]:
    """Answers in the order the guideline asks for them. Anything read from the parent's first message is
    saved before the questions start, so save order would zig-zag; the "how" line still says it came from
    their words."""
    return sorted(rows, key=lambda r: _place(engine, r["name"]))


def _place(engine: Engine, sign: str) -> float:
    """Where a question comes in the chart. One the chart leaves out (the temperature) comes where it is
    asked: just before its area's opening question (`ask_before`)."""
    spec = engine.signs.get(sign, {})
    if sign not in _PLACE and "ask_before" in spec:
        return _PLACE[spec["ask_before"]] - 0.5
    return _PLACE.get(sign, -1)


def _taken_back(store: PaediatricStore, assessment_id: str) -> dict[str, str]:
    """Answers the family took back with "go back", and what they were first."""
    was: dict[str, str] = {}
    for entry in store.audit_about("answer_undone", assessment_id):
        name, _, value = entry["detail"].split(" ", 1)[1].partition("=")
        was.setdefault(name, value)
    return was


def _answered(engine: Engine, rows: list[Any], facts: Facts, taken_back: dict[str, str]) -> list[dict[str, Any]]:
    how = engine.rules.get("display", {}).get("sources", {})
    steps = []
    for r in rows:
        name, value = r["name"], facts[r["name"]]
        spec = engine.signs.get(name)
        if spec is None:
            continue  # immunisation and other non-rule facts
        months = name == "age_months" and value is not None
        steps.append(
            {
                "question": name,
                "answer": f"{value:g} months" if months else answer_word(spec, value, r["source"]),
                "concern": bool(value) if spec.get("type") == "bool" and value is not None else None,
                "unsure": value is None,
                "how": how.get(r["source"], r["source"]),
                "quote": r["evidence"],
                "at": r["recorded_at"],
                "changed_from": answer_word(spec, json.loads(taken_back[name])) if name in taken_back else None,
            }
        )
    return steps


def _checkin(c: dict[str, Any]) -> dict[str, Any]:
    said = {True: "Yes", False: "No", None: "Not sure"}
    return {
        "status": c["status"],
        "due_at": c["due_at"],
        "sent_at": c["sent_at"],
        "answered_at": c["answered_at"],
        "outcome": OUTCOME_OF.get(c["outcome"]),
        "note": c["note"] or "",
        "answers": [
            {"question": q["text"].replace("{name}", "the child"), "answer": said[c["answers"][q["key"]]]}
            for q in c["questions"]
            if q["key"] in c["answers"]
        ],
    }
