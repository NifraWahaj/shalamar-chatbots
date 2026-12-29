"""Everything a chatbot can ask and conclude, as a chart (Description.path): what the Path tab of a case
draws, with the case's own route over it.

Layout: one column for each area, in the order they are asked. Each column is the area's questions,
then the results it can reach. A last column holds the outcomes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

from shalamar import sources
from shalamar.plug import Area, Description, Outcome

COL_W, ROW_H, TOP = 300, 92, 90
START = "The family sends a message"


def node(key: str, kind: str, label: str, x: int, y: int, **extra: Any) -> dict:
    return {"id": key, "kind": kind, "label": label, "x": x, "y": y, **extra}


def edge(a: str, b: str, label: str = "", kind: str = "flow") -> dict:
    return {"id": f"{a}->{b}", "source": a, "target": b, "label": label, "kind": kind}


def of(d: Description) -> dict | None:
    """A chatbot's chart, or None if it declares no path."""
    if not d.path:
        return None
    pages = {
        key: r.where or ", page ".join(x for x in (sources.name(d, r.source), str(r.page or "")) if x)
        for area in d.path
        for key, r in area.results.items()
    }
    used = {r.outcome for area in d.path for r in area.results.values()}
    outcomes = [o for o in d.outcomes if o.id in used]
    drawn = areas(d.path, {k: q.text for k, q in d.questions.items()}, pages, outcomes, after="start")
    return {"nodes": [node("start", "start", START, 0, TOP), *drawn["nodes"]], "edges": drawn["edges"]}


def areas(
    path: Sequence[Area],
    questions: Mapping[str, str],
    pages: Mapping[str, str],
    outcomes: Sequence[Outcome],
    *,
    after: str,
    label: str = "",
    notes: Sequence[str] = (),
) -> dict:
    """The areas and the outcomes, from the box they follow (`after`, by a line saying `label`).
    `questions`: each one's words; `pages`: where each result is written; `outcomes`: those its
    results lead to, most urgent first; `notes`: where each area is written."""
    colour = {o.id: o.colour for o in outcomes}
    nodes: list[dict] = []
    edges: list[dict] = []
    lasts: list[tuple[str, str, str]] = []  # each area's first and last question, and the one that opens it, if any
    for i, area in enumerate(path):
        x = (i + 1) * COL_W
        nodes.append(node(f"a:{i}", "area", area.title, x, 20, page=notes[i] if notes else ""))
        y = TOP
        chain = [f"q:{q}" for q in area.questions]
        gate = chain[area.gate_at] if area.gated else ""
        for q in area.questions:
            opens = {"gate": True} if f"q:{q}" == gate else {}
            nodes.append(node(f"q:{q}", "question", questions[q], x, y, sign=q, **opens))
            y += ROW_H
        for a, b in pairwise(chain):
            edges.append(edge(a, b, "yes" if a == gate else ""))
        y += 20
        for key, r in area.results.items():
            shown = {"colour": colour[r.outcome], "clinical": r.term, "page": pages[key]}
            nodes.append(node(f"c:{key}", "class", r.label, x, y, **shown))
            edges.append(edge(chain[-1], f"c:{key}", kind="classify"))
            edges.append(edge(f"c:{key}", f"t:{r.outcome}", kind="outcome"))
            y += ROW_H
        lasts.append((chain[0], chain[-1], gate))
    if lasts:
        edges.append(edge(after, lasts[0][0], label))
    # One area after another. A gated one answered "no" goes straight on to the next.
    for (_, last_q, gate), (following, _, _) in pairwise(lasts):
        edges.append(edge(last_q, following, "then", kind="next"))
        if gate and gate != last_q:
            edges.append(edge(gate, following, "no", kind="skip"))
    x = (len(path) + 1) * COL_W + 40
    for j, o in enumerate(reversed(outcomes)):
        nodes.append(node(f"t:{o.id}", "tier", o.label, x, TOP + 2 * ROW_H + j * 2 * ROW_H, colour=o.colour))
    return {"nodes": nodes, "edges": edges}


def route(d: Description, row: Mapping[str, Any]) -> dict:
    """A case's own route over the chart, as its chatbot gives it (`answered` and `found`, from `case`):
    each question answered, in order, and the results it reached (`{"result", "certain"}` for one it only
    treated as possible). One the chart does not have is left out."""
    results = {key: r for area in d.path for key, r in area.results.items()}
    drawn = {q for area in d.path for q in area.questions}
    steps = [
        {
            "sign": str(s["question"]),
            "question": d.questions[str(s["question"])].text,
            "answer": str(s.get("answer") or ""),
            "present": bool(s["concern"]) if s.get("concern") is not None else None,
            "unsure": bool(s.get("unsure")),
            "how": str(s.get("how") or ""),
            "quote": str(s.get("quote") or ""),
            "at": str(s["at"]) if s.get("at") else None,
            "changed_from": str(s["changed_from"]) if s.get("changed_from") else None,
        }
        for s in (row.get("answered") or [])
        if isinstance(s, dict) and str(s.get("question")) in drawn
    ]
    found = [
        {"name": key, "outcome": results[key].outcome, "certain": certain}
        for key, certain in map(_found, row.get("found") or [])
        if key in results
    ]
    return {"steps": steps, "findings": found}


def _found(f: Any) -> tuple[str, bool]:
    """A result a case reached, by its id, and whether it is certain."""
    return (str(f.get("result") or ""), bool(f.get("certain", True))) if isinstance(f, Mapping) else (str(f), True)
