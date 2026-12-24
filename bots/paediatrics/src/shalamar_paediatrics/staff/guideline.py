"""
The guideline for staff, from the rulebook: drawn as a flowchart (graph), and where each question comes from
(guideline_help).

It is generated rather than drawn, so it can never disagree with what the chatbot does: add a sign or a
classification to imci_rules.yaml and it appears here. The platform lays it out (src/shalamar/chart.py), as it
does any chatbot's.
"""

from __future__ import annotations

import re
from typing import Any

from shalamar import chart
from shalamar.plug import Area, Outcome, Result
from shalamar_paediatrics.description import OUTCOME_OF, SHOWN_IN
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.logic import Rules
from shalamar_paediatrics.rules.questions import collect_signs
from shalamar_paediatrics.rules.story import TIER_PLAIN

_AREA_ORDER_SKIP = {"age_scope"}


def _signs_in(module: Rules, engine: Engine) -> list[str]:
    """The questions an area can ask, in rulebook order."""
    out: list[str] = []
    # An area's opening question ("does the child have an ear problem?") is
    # drawn once, at its own area, even when another area's rule uses it.
    gates = {m.get("gated_by") for m in engine.modules if m.get("gated_by")}
    for c in module["classifications"]:
        for s in collect_signs(c["when"], engine):
            if s not in gates and s not in out and s != "age_months":
                out.append(s)
    order = list(engine.signs)
    return sorted(out, key=order.index)


def _areas(engine: Engine) -> list[dict[str, Any]]:
    """Modules grouped into the areas a reader thinks in (the three
    diarrhoea modules are one area)."""
    names = engine.rules.get("display", {}).get("areas", {})
    areas: list[dict[str, Any]] = []
    placed: set[str] = set()  # each question is drawn once, where it is first asked
    for m in engine.modules:
        if m["id"] in _AREA_ORDER_SKIP:
            continue
        label = names.get(m["id"], m["id"])
        area = next((a for a in areas if a["label"] == label), None)
        if area is None:
            area = {
                "label": label,
                "gate": m.get("gated_by"),
                "signs": [],
                "classifications": [],
                "source": m.get("source", ""),
            }
            areas.append(area)
        for s in _signs_in(m, engine):
            if s not in placed:
                area["signs"].append(s)
                placed.add(s)
        if area["gate"]:
            placed.add(area["gate"])
        area["classifications"] += m["classifications"]

    # A few questions feed no rule at all - "how many days has the cough
    # been going on" is only ever filled in from the parent's own words.
    # They still belong on the chart, so a path that includes one can draw
    # it: under the area whose opening question they share a word with.
    for sign in engine.signs:
        if sign in placed or sign == "age_months":
            continue
        area = next((a for a in areas if a["gate"] and a["gate"].split("_")[0] == sign.split("_")[0]), None)
        if area is not None:
            area["signs"].append(sign)
            placed.add(sign)
    return areas


def graph(engine: Engine) -> dict[str, Any]:
    """The whole guideline: the child's age first, then its areas as the platform draws any chatbot's."""
    plain = engine.rules.get("display", {}).get("classifications", {})
    infant = next(c for m in engine.modules if m["id"] == "age_scope" for c in m["classifications"])
    too_young = f"c:{infant['name']}"
    age = "q:age_months"
    nodes = [
        chart.node("start", "start", "Parent sends a message", 0, chart.TOP),
        chart.node(age, "question", "How old is the child?", 0, chart.TOP + chart.ROW_H, sign="age_months"),
        chart.node(
            too_young,
            "class",
            plain.get(infant["name"], infant["name"]),
            0,
            chart.TOP + 3 * chart.ROW_H,
            colour=SHOWN_IN[infant["colour"]],
            clinical=infant["name"],
            page=infant.get("source", ""),
        ),
    ]
    edges = [
        chart.edge("start", age),
        chart.edge(age, too_young, "under 2 months"),
        chart.edge(too_young, f"t:{OUTCOME_OF['pink']}", kind="outcome"),
    ]
    drawn = _drawn(engine, plain, after=age)
    return {"nodes": nodes + drawn["nodes"], "edges": edges + drawn["edges"]}


def _drawn(engine: Engine, plain: dict[str, str], after: str) -> dict[str, Any]:
    """The areas, under the question `after`."""
    areas = _areas(engine)
    drawn: dict[str, Any] = chart.areas(
        [
            Area(
                a["label"],
                (*([a["gate"]] if a["gate"] else []), *a["signs"]),
                {
                    c["name"]: Result(plain.get(c["name"], c["name"]), OUTCOME_OF[c["colour"]], term=c["name"])
                    for c in a["classifications"]
                },
                gated=bool(a["gate"]),
            )
            for a in areas
        ],
        {sign: question_of(engine, sign) for sign in engine.signs},
        {c["name"]: c.get("source") or a["source"] for a in areas for c in a["classifications"]},
        [Outcome(OUTCOME_OF[c], TIER_PLAIN[c], SHOWN_IN[c]) for c in ("pink", "yellow", "green")],
        after=after,
        label="2 months or older",
        notes=[a["source"] for a in areas],
    )
    return drawn


def question_of(engine: Engine, sign: str) -> str:
    spec = engine.signs[sign]
    # A sign never asked (opened by the parent's words) has no question: say what it means.
    return " ".join(spec.get("question", spec.get("means", sign)).split())


# Who can answer a question (the rulebook's `reportable`).
_WHO = {
    "parent": "The parent answers from what they know.",
    "coached": "The parent checks this themselves, following instructions.",
}
_PAGE = re.compile(r"IMNCI p\.?\s*(\d+)")


def guideline_help(engine: Engine) -> dict[str, dict[str, Any]]:
    """For every question: what it records, and every rule that reads it,
    with the guideline and booklet page it comes from. Built from the
    rulebook itself, so it can never disagree with what the chatbot does."""
    records = engine.rules.get("display", {}).get("signs", {})
    out = {}
    for sign, spec in engine.signs.items():
        rules: list[dict[str, Any]] = []
        for module in engine.modules:
            for rule in _read_by(engine, module, sign):
                # Several modules can share one area: its opening question is listed once.
                if "area" not in rule or all(r.get("area") != rule["area"] for r in rules):
                    rules.append(rule)
        out[sign] = {
            "question": " ".join(spec.get("question", "").split()),
            "records": records.get(sign) or " ".join(spec.get("means", "").replace("TRUE if ", "").split()),
            "who": _WHO.get(spec.get("reportable"), ""),
            "rules": rules,
            "pages": sorted({r["page"] for r in rules if r["page"]}),
        }
    return out


def _read_by(engine: Engine, module: Rules, sign: str) -> list[dict[str, Any]]:
    """The rules of this module that read this question."""
    plain = engine.rules.get("display", {}).get("classifications", {})
    source = module.get("source", "")
    rules: list[dict[str, Any]] = []
    if module.get("gated_by") == sign:
        area = module["id"].split("_")[0]
        opens = {"name": f"A yes opens the {area} questions", "area": area, "colour": None}
        rules.append({**opens, "source": source, "page": _first_page(source)})
    for c in module["classifications"]:
        if sign in collect_signs(c["when"], engine):
            name = plain.get(c["name"], c["name"].replace("_", " ").title())
            src = c.get("source") or source
            rules.append({"name": name, "colour": c["colour"], "source": src, "page": _first_page(src)})
    return rules


def _first_page(source: str) -> int | None:
    m = _PAGE.search(source or "")
    return int(m.group(1)) if m else None
