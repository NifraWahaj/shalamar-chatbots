"""
Why the engine decided what it decided, told for staff who are not technical: which areas were checked and what
was found, why the recommendation is what it is, where the chatbot played safe, and what the parent actually
said.

"Go to emergency" is not reviewable on its own. A clinician checking this tool needs to see which rule fired,
which answers fed it, and - just as important - what could NOT be ruled out, since that is what drives most
escalations. UNKNOWN is a clinical state with its own consequences, so it is shown rather than hidden.

A read-only view, on the engine's own verdicts: nothing here can change a decision. The wording comes from
`display` in the rulebook, so a clinician can correct it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from shalamar_paediatrics.rules.engine import Engine, Finding, Result
from shalamar_paediatrics.rules.logic import TRUE, UNKNOWN, Condition, Facts, Rules, Sources
from shalamar_paediatrics.rules.questions import collect_signs

TIER_PLAIN = {
    "pink": "Go to Shalamar emergency now",
    "yellow": "Should be seen at Shalamar today",
    "green": "Can be cared for at home",
}


def story(
    engine: Engine,
    facts: Facts,
    sources: Sources,
    evidence: dict[str, str],
    pending: str | None = None,
    finished: bool = False,
) -> dict[str, Any]:
    """The whole account of one check, for its case page."""
    result = engine.classify(facts, sources)
    # Once an emergency is certain the chatbot stops asking, so what it did not ask was not "played
    # safe" and is no gap: it could not have changed anything.
    settled = any(f.colour == "pink" and f.certain for f in result.findings)
    reasons, cautious = _reasons(engine, facts, result, settled)
    spec = engine.signs.get(pending) if pending else None
    return {
        "headline": {
            "colour": result.colour,
            "text": _headline(engine, facts, result),
            "finished": finished,
            "settled": settled,
        },
        "age": facts.get("age_months"),
        "areas": _areas(engine, facts, result, pending, settled),
        "reasons": reasons,
        "cautious": cautious,
        "shaky": _shaky(engine, result),
        "answers": _answers(engine, facts, sources, evidence),
        "pending": (
            {
                "id": pending,
                "question": " ".join(spec["question"].split()),
                "type": spec.get("type"),
                "polarity": spec.get("polarity", "yes"),
            }
            if spec
            else None
        ),
    }


def answer_word(spec: Rules, value: Any) -> str:
    """What the parent actually said, not whether the sign is present -
    "Is your child drinking normally?" answered No is the sign PRESENT."""
    if value is None:
        return "Not sure"
    if spec.get("type") == "number":
        if not isinstance(value, (int, float)):
            return str(value)
        return f"{value:g} °F" if spec.get("unit") == "temperature" else f"{value:g}"
    said_yes = value if spec.get("polarity", "yes") == "yes" else not value
    return "Yes" if said_yes else "No"


def _headline(engine: Engine, facts: Facts, result: Result) -> str:
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    if result.colour == "green" and "not_covered" in engine.rules and all(facts.get(g) is False for g in gates):
        return str(engine.rules["not_covered"]["header"])
    return TIER_PLAIN[result.colour]


def _label(finding: Finding, names: dict[str, str]) -> str:
    """The plain name of a finding. One that could not be ruled out says so;
    one held at "seen today" drops the booklet's own urgency from the name
    ("Severely dried out - needs emergency care") so the two cannot clash."""
    text = names.get(finding.name, finding.name)
    if finding.capped:
        return text.split(" - ")[0] + " (possible) - needs to be seen today"
    return text if finding.certain else text + " (possible)"


# ---- areas: one line per thing the guideline checks ----------------------------------------------
# Several modules share one area (diarrhoea): the most telling is kept.
_RANK = {"concern": 4, "asking": 3, "open": 2, "fine": 1, "skipped": 0, "waiting": 0}


def _areas(engine: Engine, facts: Facts, result: Result, pending: str | None, settled: bool) -> list[dict[str, Any]]:
    named = engine.rules.get("display", {}).get("areas", {})
    areas: dict[str, dict[str, Any]] = {}
    for module in engine.modules:
        found = [f for f in result.findings if f.module == module["id"]]
        if module["id"] == "age_scope" and not found:
            continue
        label = named.get(module["id"], module["id"].replace("_", " "))
        row = _area(engine, module, found, facts, pending)
        kept = areas.get(label)
        if kept is None or _tells_more(row, kept):
            areas[label] = {"label": label, **row}
    if settled:
        for row in areas.values():
            if row["status"] in ("waiting", "open", "asking"):
                row.update(status="skipped", text="Not needed - the outcome was already clear")
    return list(areas.values())


def _tells_more(row: dict[str, Any], kept: dict[str, Any]) -> bool:
    if row["status"] == kept["status"] == "concern":
        return bool(row["colour"] == "pink" and kept["colour"] != "pink")
    return _RANK[row["status"]] > _RANK[kept["status"]]


def _area(engine: Engine, module: Rules, found: list[Finding], facts: Facts, pending: str | None) -> dict[str, Any]:
    names = engine.rules.get("display", {}).get("classifications", {})
    gate = module.get("gated_by")
    signs = {sign for c in module["classifications"] for sign in collect_signs(c["when"], engine)}
    signs |= {gate} if gate else set()
    danger = module["id"] == "danger_signs"
    worst = next((f for f in found if f.colour != "green"), None)
    if worst:
        return _row("concern", worst.colour, _label(worst, names), _clinical(worst), module)
    if gate and facts.get(gate, True) is False:
        return _row("skipped", None, "Skipped - the parent said no")
    if pending and pending in signs:
        return _row("asking", None, "Asking about this now")
    if found:
        fine = names.get(found[0].name, "Nothing worrying found")
        return _row("fine", "green", fine, _clinical(found[0]), module)
    if (gate and gate not in facts) or (danger and not any(s in facts for s in signs)):
        return _row("waiting", None, "Not asked yet")
    if danger:
        return _row("fine", "green", "None found", module=module)
    return _row("open", None, "Not finished")


def _row(status: str, colour: str | None, text: str, clinical: str = "", module: Rules | None = None) -> dict[str, Any]:
    page = module.get("source", "") if module else ""
    return {"status": status, "colour": colour, "text": text, "clinical": clinical, "page": page}


def _clinical(finding: Finding) -> str:
    return finding.name.replace("_", " ").title()


# ---- reasons: why the recommendation is what it is -----------------------------------------------
def _reasons(
    engine: Engine, facts: Facts, result: Result, settled: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What decided the outcome, and what was only treated as possible."""
    rules = {c["name"]: (c, m) for m in engine.modules for c in m["classifications"]}
    names = engine.rules.get("display", {}).get("classifications", {})
    reasons, cautious = [], []
    for f in result.findings:
        if f.colour != result.colour or f.colour == "green":
            continue
        rule, module = rules[f.name]
        entry = {
            "title": _label(f, names),
            "page": rule.get("source") or module.get("source", ""),
            "colour": f.colour,
            "clinical": _clinical(f),
        }
        if f.certain:
            reasons.append({**entry, "text": _drove(rule, engine, facts), "certain": True})
        elif not settled:
            cautious.append({**entry, "text": _played_safe(rule, engine, facts)})
    return reasons, cautious


def _drove(rule: Rules, engine: Engine, facts: Facts) -> str:
    drove = _phrases(_cond_leaves(rule["when"], TRUE, engine, facts), engine, facts)
    return f"The parent said {_and(drove)}." if drove else "The answers match this rule."


def _played_safe(rule: Rules, engine: Engine, facts: Facts) -> str:
    unknown = _cond_leaves(rule["when"], UNKNOWN, engine, facts)
    unsure = [c for c in unknown if _asked(c, engine, facts)]
    unasked = [c for c in unknown if c not in unsure]
    bits = []
    if unsure:
        bits.append("the parent was not sure whether " + _and(_phrases(unsure, engine, facts)))
    if unasked:
        bits.append("it is not yet known whether " + _and(_phrases(unasked, engine, facts)))
    why = _and(bits)
    return (
        why[:1].upper() + why[1:] + ". " if bits else ""
    ) + "Rather than risk missing it, the chatbot treats it as possible."


def _shaky(engine: Engine, result: Result) -> list[str]:
    """The checks the parent did themselves that a finding rests on."""
    phrases = engine.rules.get("display", {}).get("signs", {})
    low = engine.confidence_map.get("low_threshold", 0.0)
    deciding = [f for f in result.findings if f.colour == result.colour and f.colour != "green"]
    return sorted({phrases.get(w, w.replace("_", " ")) for f in deciding if f.confidence < low for w in f.weak_signs})


def _answers(engine: Engine, facts: Facts, sources: Sources, evidence: dict[str, str]) -> list[dict[str, Any]]:
    """What the parent told us, in the rulebook's order."""
    how = engine.rules.get("display", {}).get("sources", {})
    told = [(name, spec) for name, spec in engine.signs.items() if name in facts and spec and name != "age_months"]
    return [
        {
            "question": " ".join(spec.get("question", "").split()),
            "answer": answer_word(spec, facts[name]),
            "present": bool(facts[name]) if spec.get("type") == "bool" and facts[name] is not None else None,
            "how": how.get(sources.get(name, ""), ""),
            "less_certain": sources.get(name) == "asked_coached",
            "quote": evidence.get(name, ""),
        }
        for name, spec in told
    ]


# ---- the conditions behind a rule, in words --------------------------------------------------------
def _children(cond: Condition) -> list[Condition]:
    if isinstance(cond, str):
        return []
    if "not" in cond:
        return [cond["not"]]
    return next((cond[key] for key in ("any_of", "all_of", "of") if key in cond), [])


def _cond_leaves(cond: Condition, want: str, engine: Engine, facts: Facts) -> list[Condition]:
    """The conditions under `cond` whose verdict is `want`, so they can be phrased from the rulebook."""
    if engine.evaluate(cond, facts) != want:
        return []
    if isinstance(cond, dict) and "not" in cond:
        return []  # the leaves inside a negation mean the opposite
    if isinstance(cond, dict) and "ref" in cond:
        body = engine.derived.get(cond["ref"], {})
        # "any danger sign" says less than WHICH danger sign; a derived
        # threshold (fast breathing) is already the most useful phrase.
        return [cond] if "from" in body else _cond_leaves(body, want, engine, facts)
    kids = _children(cond)
    if not kids:
        return [cond]
    out: list[Condition] = []
    for k in kids:
        out += _cond_leaves(k, want, engine, facts)
    return out


def _leaf_phrase(cond: Condition, display: Rules, facts: Facts) -> str | None:
    signs: dict[str, str] = display.get("signs", {})
    derived: dict[str, str] = display.get("derived", {})
    if isinstance(cond, str):
        return signs.get(cond)
    if "is" in cond:
        return signs.get(cond["is"])
    if "ref" in cond:
        phrase: str | None = derived.get(cond["ref"])
        if phrase and cond["ref"] == "fast_breathing" and facts.get("breaths_per_minute") is not None:
            phrase += f" ({facts['breaths_per_minute']:g} breaths a minute)"
        return phrase
    for op, word in (("gt", "more than"), ("gte", "at least"), ("lt", "under"), ("lte", "at most")):
        if op in cond:
            sign, val = cond[op]
            if sign == "age_months":
                return f"the child is {word} {val:g} months old"
            counts = display.get("counts", {})
            if sign in counts:
                return f"{counts[sign]} {word} {val:g} days"
            label = signs.get(sign, sign.replace("_", " "))
            return f"{label}: {word} {val:g}"
    return None


def _phrases(conds: Iterable[Condition], engine: Engine, facts: Facts) -> list[str]:
    display = engine.rules.get("display", {})
    said = (_leaf_phrase(c, display, facts) for c in conds)
    return list(dict.fromkeys(phrase for phrase in said if phrase))


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _asked(cond: Condition, engine: Engine, facts: Facts) -> bool:
    """Whether a leaf was asked and answered "not sure", as opposed to
    never asked at all."""
    if isinstance(cond, str):
        return cond in facts
    if "is" in cond:
        return cond["is"] in facts
    if "ref" in cond:
        return engine.derived.get(cond["ref"], {}).get("from") in facts
    return any(cond[op][0] in facts for op in ("gt", "gte", "lt", "lte") if op in cond)
