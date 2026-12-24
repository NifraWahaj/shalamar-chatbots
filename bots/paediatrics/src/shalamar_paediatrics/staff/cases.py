"""
The checks for the staff pages: the list of them, and what one of them did (path).

Read-only. Nothing here can change an assessment or a decision. The path a child took is an ordered list of the
questions answered, so the page can draw it over the guideline's flowchart (guideline.py).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from shalamar import cases
from shalamar_paediatrics.description import DESCRIPTION, OUTCOME_OF
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.logic import Facts
from shalamar_paediatrics.rules.story import TIER_PLAIN, answer_word, story
from shalamar_paediatrics.staff import movecase
from shalamar_paediatrics.staff.case_chat import annotated_chat
from shalamar_paediatrics.staff.guideline import graph, question_of
from shalamar_paediatrics.store import PaediatricStore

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


def path(engine: Engine, store: PaediatricStore, assessment_id: str) -> dict[str, Any] | None:
    """What one conversation did: each question in the order it was
    answered, the answer, how it was obtained, the findings and outcome."""
    a = store.assessment(assessment_id)
    if a is None:
        return None
    rows = _in_chart_order(engine, store.answers(assessment_id))
    facts = {r["name"]: json.loads(r["value"]) for r in rows}
    sources = {r["name"]: r["source"] for r in rows}
    evidence = {r["name"]: r["evidence"] for r in rows}
    result = engine.classify(facts, sources)
    finished = a["state"] == "complete"
    return {
        "id": assessment_id,
        "state": a["state"],
        "steps": _steps(engine, rows, facts, _taken_back(store, assessment_id)),
        "findings": [{"name": f.name, "colour": f.colour, "certain": f.certain} for f in result.findings],
        # What the family was told, as on the list; a check still under way: so far.
        "outcome": a["colour"] if finished else result.colour,
        "rules_version": a["rules_version"],
        "finished": finished,
        "story": _as_told(story(engine, facts, sources, evidence, None, finished=finished), a, finished),
        "immunisation": facts.get("immunisation_up_to_date", "not asked"),
        "chat": annotated_chat(engine, store, assessment_id, rows, facts),
        "checkins": [_checkin(c) for c in store.checkins_for(assessment_id)],
        # Shown on the case so a move is never silent, and taken from the Audit Log rather
        # than kept beside the record, so there is only one account of it.
        "moves": movecase.moves(store, assessment_id),
        "siblings": movecase.siblings(store, assessment_id),
    }


def _in_chart_order(engine: Engine, rows: list[Any]) -> list[Any]:
    """Answers in the order the guideline asks for them. Anything read from the parent's first message is
    saved before the questions start, so save order would zig-zag; the "how" line still says it came from
    their words."""
    questions = [(i, n) for i, n in enumerate(graph(engine)["nodes"]) if n["id"].startswith("q:")]
    position = {n["id"][2:]: (n["x"], n["y"], i) for i, n in questions}
    return sorted(rows, key=lambda r: position.get(r["name"], (-1, -1, -1)))


def _taken_back(store: PaediatricStore, assessment_id: str) -> dict[str, str]:
    """Answers the family took back with "go back", and what they were first."""
    was: dict[str, str] = {}
    for entry in store.audit_about("answer_undone", assessment_id):
        name, _, value = entry["detail"].split(" ", 1)[1].partition("=")
        was.setdefault(name, value)
    return was


def _steps(engine: Engine, rows: list[Any], facts: Facts, taken_back: dict[str, str]) -> list[dict[str, Any]]:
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
                "sign": name,
                "question": question_of(engine, name),
                "answer": f"{value:g} months" if months else answer_word(spec, value),
                "present": (bool(value) if spec.get("type") == "bool" and value is not None else None),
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
        "outcome": cases.checkin_result(DESCRIPTION, OUTCOME_OF.get(c["outcome"])),
        "note": c["note"] or "",
        "answers": [
            {"question": q["text"].replace("{name}", "the child"), "answer": said[c["answers"][q["key"]]]}
            for q in c["questions"]
            if q["key"] in c["answers"]
        ],
    }


def _as_told(told_by_answers: dict[str, Any], a: Any, finished: bool) -> dict[str, Any]:
    """The case page's headline is the outcome the family was told, like everything else on the
    staff pages; the rest of the story is worked from the answers."""
    told = a["colour"]
    if finished and told in TIER_PLAIN and told_by_answers["headline"]["colour"] != told:
        told_by_answers["headline"].update(colour=told, text=TIER_PLAIN[told])
    return told_by_answers
