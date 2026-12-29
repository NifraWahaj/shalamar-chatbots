"""
The guideline as staff see it, from the rulebook: the questions of each area and what they can lead to (path),
and where each question comes from (questions). The platform draws both, as it does any chatbot's
(src/shalamar/chart.py, src/shalamar/sources.py).

Both are made from the rules themselves, so they can never disagree with what the chatbot does: add a sign or
a classification to imci_rules.yaml and it appears here.
"""

from __future__ import annotations

import re
from typing import Any

from shalamar.plug import Area, Question, Result, Rule
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.logic import Rules
from shalamar_paediatrics.rules.questions import collect_signs

# The booklet's colours, which its rules and records keep, and the outcomes the platform shows.
OUTCOME_OF = {"pink": "emergency", "yellow": "seen_today", "green": "home_care"}
BOOKLET = "imnci-2019"  # the id of the document every rule names a page of (description.py)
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


def _grouped(engine: Engine) -> list[dict[str, Any]]:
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
                "before": _beside(engine, "ask_before", m.get("gated_by")),
                "signs": _beside(engine, "ask_after", m.get("gated_by")),
                "classifications": [],
                "source": m.get("source", ""),
            }
            areas.append(area)
            placed.update(area["before"], area["signs"])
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


def _beside(engine: Engine, when: str, gate: str | None) -> list[str]:
    """The questions the rulebook puts just before or after an area's opening one (`ask_before`: the
    temperature, before fever; `ask_after`: any vomiting, after diarrhoea)."""
    return [s for s, spec in engine.signs.items() if gate and spec.get(when) == gate]


def path(engine: Engine) -> tuple[Area, ...]:
    """The child's age, then each area of the guideline in the order it is asked."""
    plain = engine.rules.get("display", {}).get("classifications", {})
    age = next(m for m in engine.modules if m["id"] == "age_scope")
    asked = [
        Area(
            a["label"],
            (*a["before"], *([a["gate"]] if a["gate"] else []), *a["signs"]),
            {c["name"]: _result(c, a["source"], plain) for c in a["classifications"]},
            gated=bool(a["gate"]),
            gate_at=len(a["before"]),
        )
        for a in _grouped(engine)
    ]
    too_young = {c["name"]: _result(c, age.get("source", ""), plain) for c in age["classifications"]}
    return (Area("Age", ("age_months",), too_young), *asked)


def _result(rule: Rules, source: str, plain: dict[str, str]) -> Result:
    where = str(rule.get("source") or source)
    return Result(
        str(plain.get(rule["name"], rule["name"])),
        OUTCOME_OF[str(rule["colour"])],
        source=BOOKLET,
        page=page_of(where),
        term=str(rule["name"]),
        where=where,
    )


def question_of(engine: Engine, sign: str) -> str:
    if sign == "age_months":
        return "How old is the child?"
    spec = engine.signs[sign]
    # A sign never asked (opened by the parent's words) has no question: say what it means.
    return " ".join(spec.get("question", spec.get("means", sign)).split())


# Who can answer a question (the rulebook's `reportable`).
_WHO = {
    "parent": "The parent answers from what they know.",
    "coached": "The parent checks this themselves, following instructions.",
}
_PAGE = re.compile(r"IMNCI p\.?\s*(\d+)")


def questions(engine: Engine) -> dict[str, Question]:
    """For every question: what it records, and every rule that reads it, with the booklet page it is on."""
    records = engine.rules.get("display", {}).get("signs", {})
    out = {}
    for sign, spec in engine.signs.items():
        # Several modules can share one area: its opening question is listed once.
        rules = {rule.name: rule for module in reversed(engine.modules) for rule in _read_by(engine, module, sign)}
        out[sign] = Question(
            text=question_of(engine, sign),
            records=records.get(sign) or " ".join(spec.get("means", "").replace("TRUE if ", "").split()),
            who=_WHO.get(spec.get("reportable"), ""),
            rules=tuple(reversed(rules.values())),
        )
    return out


def _read_by(engine: Engine, module: Rules, sign: str) -> list[Rule]:
    """The rules of this module that read this question, the last first."""
    plain = engine.rules.get("display", {}).get("classifications", {})
    source = module.get("source", "")
    rules = []
    if module.get("gated_by") == sign:
        area = module["id"].split("_")[0]
        rules.append(_rule(f"A yes opens the {area} questions", "", source))
        for reading in engine.signs.values():
            if (opens := reading.get("opens")) and opens["sign"] == sign:
                rules.append(_rule(f"{_reading(opens)} counts as a yes, and this is not asked", "", source))
    opens = engine.signs[sign].get("opens")
    if opens and module.get("gated_by") == opens["sign"]:
        rules.append(_rule(f"{_reading(opens)} opens the {module['id'].split('_')[0]} questions", "", source))
    for c in module["classifications"]:
        if sign in collect_signs(c["when"], engine):
            name = plain.get(c["name"], c["name"].replace("_", " ").title())
            rules.append(_rule(name, OUTCOME_OF[c["colour"]], c.get("source") or source))
    return rules[::-1]


def _reading(opens: Rules) -> str:
    return f"A temperature of {opens['at_least']:g} °F or above"


def _rule(name: str, outcome: str, where: str) -> Rule:
    return Rule(name, outcome=outcome, source=BOOKLET, page=page_of(where), where=where)


def page_of(where: str) -> int | None:
    """The first booklet page a rule's source names."""
    m = _PAGE.search(where)
    return int(m.group(1)) if m else None
