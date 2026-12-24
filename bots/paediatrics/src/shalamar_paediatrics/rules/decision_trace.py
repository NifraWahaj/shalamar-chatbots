"""
Why the engine decided what it decided, as data.

This is a read-only view. It runs the same `evaluate` the engine runs, on
the same facts, and records the verdict at every node of every rule rather
than only the final answer. Nothing here can change a decision - if this
file were deleted the triage behaviour would be identical.

It exists because "go to emergency" is not reviewable on its own. A
clinician checking this tool needs to see which rule fired, which answers
fed it, how far each answer can be relied on, and - just as important -
what could NOT be ruled out, since that is what drives most escalations.

Three-valued throughout: TRUE, FALSE, UNKNOWN. UNKNOWN is not a missing
value to be filled in later, it is a clinical state with its own
consequences, so it is shown rather than hidden.
"""

from __future__ import annotations

from shalamar_paediatrics.rules.engine import FALSE, TRUE, UNKNOWN


def _label(finding, names: dict) -> str:
    """The plain name of a finding. One that could not be ruled out says so;
    one held at "seen today" drops the booklet's own urgency from the name
    ("Severely dried out - needs emergency care") so the two cannot clash."""
    text = names.get(finding.name, finding.name)
    if getattr(finding, "capped", False):
        return text.split(" - ")[0] + " (possible) - needs to be seen today"
    return text if finding.certain else text + " (possible)"


def _plain(name: str) -> str:
    return name.replace("_", " ")


def describe(cond, engine) -> str:
    """One line of plain English for a condition node."""
    if isinstance(cond, str):
        return _plain(cond)
    if not isinstance(cond, dict):
        return "?"
    if "always" in cond:
        return "nothing more severe applied"
    if "is" in cond:
        return _plain(cond["is"])
    if "ref" in cond:
        derived = engine.rules.get("derived", {}).get(cond["ref"], {})
        if "age_thresholds" in derived:
            bands = "; ".join(
                f"{b['at_least']}+ breaths/min at {b['age_from']}-{b['age_to']} months"
                for b in derived["age_thresholds"]
            )
            return f"fast breathing ({bands})"
        return _plain(cond["ref"])
    if "not" in cond:
        return "not " + describe(cond["not"], engine)
    if "any_of" in cond:
        return "any of"
    if "all_of" in cond:
        return "all of"
    if "at_least" in cond:
        return f"at least {cond['at_least']} of"
    for op, word in (("gt", "more than"), ("gte", "at least"), ("lt", "less than"), ("lte", "at most")):
        if op in cond:
            sign, val = cond[op]
            return f"{_plain(sign)} {word} {val}"
    return "?"


def _children(cond):
    if not isinstance(cond, dict):
        return []
    if "not" in cond:
        return [cond["not"]]
    for key in ("any_of", "all_of"):
        if key in cond:
            return cond[key]
    if "at_least" in cond:
        return cond["of"]
    return []


def tree(cond, engine, facts) -> dict:
    """A condition, its verdict, and the verdict of everything under it.

    The children are what makes this useful: a rule that came out TRUE is
    not interesting on its own, but a rule that came out UNKNOWN because
    exactly one of its four branches was never answered tells you what to
    ask next.
    """
    node = {
        "text": describe(cond, engine),
        "verdict": engine.evaluate(cond, facts),
        "children": [tree(c, engine, facts) for c in _children(cond)],
    }
    # A bare sign that carries an answer: show the answer inline, so a
    # reader does not have to cross-reference the facts panel.
    if isinstance(cond, str) and cond in facts:
        node["value"] = facts[cond]
    elif isinstance(cond, dict) and "is" in cond and cond["is"] in facts:
        node["value"] = facts[cond["is"]]
    return node


def build(engine, facts: dict, sources: dict, evidence: dict, pending: str | None = None) -> dict:
    """The full decision state for one assessment."""
    weights = engine.rules.get("confidence", {})
    signs = engine.rules.get("signs", {})

    fact_rows = []
    for name, value in facts.items():
        source = sources.get(name, "")
        fact_rows.append(
            {
                "name": _plain(name),
                "id": name,
                "value": value,
                "source": source,
                "weight": weights.get(source, weights.get("default", 1.0)),
                "evidence": evidence.get(name, ""),
                "question": signs.get(name, {}).get("question", ""),
            }
        )
    fact_rows.sort(key=lambda r: r["name"])

    modules = []
    for module in engine.modules:
        gate = module.get("gated_by")
        gate_verdict = engine.evaluate(gate, facts) if gate else TRUE
        applies = gate_verdict == TRUE

        rules = []
        fired = False
        for c in module["classifications"]:
            verdict = engine.evaluate(c["when"], facts)
            rules.append(
                {
                    "name": _plain(c["name"]),
                    "colour": c["colour"],
                    "verdict": verdict,
                    # Severity order matters: the first TRUE wins, and anything
                    # UNKNOWN above it is what forces an escalation.
                    "fired": applies and verdict == TRUE and not fired,
                    "when": tree(c["when"], engine, facts),
                }
            )
            if applies and verdict == TRUE:
                fired = True

        modules.append(
            {
                "id": _plain(module["id"]),
                "source": module.get("source", ""),
                "gated_by": _plain(gate) if isinstance(gate, str) else None,
                "gate_verdict": gate_verdict,
                "applies": applies,
                "rules": rules,
            }
        )

    result = engine.classify(facts, sources)
    return {
        "facts": fact_rows,
        "modules": modules,
        "findings": [
            {
                "module": _plain(f.module),
                "name": _plain(f.name),
                "colour": f.colour,
                "certain": f.certain,
                "reason": f.reason,
                "confidence": round(f.confidence, 2),
                "weak_signs": [_plain(s) for s in f.weak_signs],
            }
            for f in result.findings
        ],
        "result": {
            "colour": result.colour,
            "tier": result.tier,
            "action": result.action,
            "escalated": result.escalated,
            "unanswered": [_plain(u) for u in result.unanswered],
        },
        "pending": _plain(pending) if pending else None,
        "settled": any(f.colour == "pink" and f.certain for f in result.findings),
        "verdicts": {"true": TRUE, "false": FALSE, "unknown": UNKNOWN},
    }


# ----------------------------------------------------------------------
# The same decision, told as a story for someone who is not technical.
#
# Everything above is the engine's own vocabulary - rule names, three-
# valued verdicts, confidence weights. That is what a technical reviewer
# needs and it stays available. This is what anyone else needs: which
# areas were checked and what was found, why the recommendation is what it
# is, where the assistant played safe, and what the parent actually said.
# The wording comes from `display` in the rulebook so a clinician can
# correct it; nothing here can change an outcome.
# ----------------------------------------------------------------------

_TIER_PLAIN = {
    "pink": "Go to Shalamar emergency now",
    "yellow": "Should be seen at Shalamar today",
    "green": "Can be cared for at home",
}


def _leaves(node: dict, verdict: str, out: list) -> list:
    """Condition leaves with this verdict. A leaf is a sign, a derived
    sign, or a comparison - anything without children of its own."""
    if node["verdict"] != verdict:
        return out
    if not node["children"]:
        out.append(node)
    for child in node["children"]:
        _leaves(child, verdict, out)
    return out


def _leaf_phrase(cond, display: dict, facts: dict) -> str | None:
    signs, derived = display.get("signs", {}), display.get("derived", {})
    if isinstance(cond, str):
        return signs.get(cond)
    if not isinstance(cond, dict):
        return None
    if "is" in cond:
        return signs.get(cond["is"])
    if "ref" in cond:
        phrase = derived.get(cond["ref"])
        if cond["ref"] == "fast_breathing" and facts.get("breaths_per_minute") is not None:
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


def _cond_leaves(cond, want: str, engine, facts) -> list:
    """The conditions under `cond` whose verdict is `want`, as source dicts
    (not the rendered tree), so they can be phrased from the rulebook."""
    if cond is None or engine.evaluate(cond, facts) != want:
        return []
    if isinstance(cond, dict) and "not" in cond:
        return []  # the leaves inside a negation mean the opposite
    if isinstance(cond, dict) and "ref" in cond:
        body = engine.rules.get("derived", {}).get(cond["ref"], {})
        # "any danger sign" says less than WHICH danger sign; a derived
        # threshold (fast breathing) is already the most useful phrase.
        return [cond] if "from" in body else _cond_leaves(body, want, engine, facts)
    kids = _children(cond)
    if not kids:
        return [cond]
    out = []
    for k in kids:
        out += _cond_leaves(k, want, engine, facts)
    return out


def _phrases(conds, display, facts) -> list[str]:
    seen = []
    for c in conds:
        p = _leaf_phrase(c, display, facts)
        if p and p not in seen:
            seen.append(p)
    return seen


def _and(items: list[str]) -> str:
    if not items:
        return ""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _answer_word(spec: dict, value) -> str:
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


def story(
    engine, facts: dict, sources: dict, evidence: dict, pending: str | None = None, finished: bool = False
) -> dict:
    display = engine.rules.get("display", {})
    names = display.get("classifications", {})
    area_names = display.get("areas", {})
    sign_phrase = display.get("signs", {})
    how = display.get("sources", {})

    result = engine.classify(facts, sources)
    by_module: dict[str, list] = {}
    for f in result.findings:
        by_module.setdefault(f.module, []).append(f)
    rules = {c["name"]: c for m in engine.modules for c in m["classifications"]}

    # --- areas: one line per thing the guideline checks ------------------
    areas: dict[str, dict] = {}
    rank = {"concern": 4, "asking": 3, "open": 2, "fine": 1, "skipped": 0, "waiting": 0}
    for module in engine.modules:
        mid = module["id"]
        label = area_names.get(mid, mid.replace("_", " "))
        gate = module.get("gated_by")
        found = by_module.get(mid, [])
        signs_here = set()
        for c in module["classifications"]:
            signs_here |= set(_flat_signs(c["when"], engine))
        if gate:
            signs_here.add(gate)

        if mid == "age_scope" and not found:
            continue
        worst = next((f for f in found if f.colour != "green"), None)
        if worst:
            row = {
                "status": "concern",
                "colour": worst.colour,
                "text": _label(worst, names),
                "clinical": worst.name.replace("_", " ").title(),
                "page": module.get("source", ""),
            }
        elif gate and gate in facts and facts[gate] is False:
            row = {
                "status": "skipped",
                "colour": None,
                "text": "Skipped - the parent said no",
                "clinical": "",
                "page": "",
            }
        elif pending and pending in signs_here:
            row = {"status": "asking", "colour": None, "text": "Asking about this now", "clinical": "", "page": ""}
        elif found:
            f = found[0]
            row = {
                "status": "fine",
                "colour": "green",
                "text": names.get(f.name, "Nothing worrying found"),
                "clinical": f.name.replace("_", " ").title(),
                "page": module.get("source", ""),
            }
        elif (gate and gate not in facts) or (mid == "danger_signs" and not any(s in facts for s in signs_here)):
            row = {"status": "waiting", "colour": None, "text": "Not asked yet", "clinical": "", "page": ""}
        elif mid == "danger_signs":
            row = {
                "status": "fine",
                "colour": "green",
                "text": "None found",
                "clinical": "",
                "page": module.get("source", ""),
            }
        else:
            row = {"status": "open", "colour": None, "text": "Not finished", "clinical": "", "page": ""}

        # Several modules share one area (diarrhoea): keep the most telling.
        prev = areas.get(label)
        if (
            prev is None
            or rank[row["status"]] > rank[prev["status"]]
            or (row["status"] == prev["status"] == "concern" and row["colour"] == "pink" and prev["colour"] != "pink")
        ):
            areas[label] = {"label": label, **row}

    # --- reasons: why the recommendation is what it is -------------------
    reasons, cautious = [], []
    # Once an emergency is certain the assistant stops asking, so what it
    # did not ask was not "played safe" - it could not change anything.
    settled_now = any(f.colour == "pink" and f.certain for f in result.findings)
    for f in result.findings:
        if f.colour != result.colour or f.colour == "green":
            continue
        rule = rules.get(f.name, {})
        found_in: dict = next((m for m in engine.modules if m["id"] == f.module), {})
        page = rule.get("source") or found_in.get("source", "")
        plain = _label(f, names)
        if f.certain:
            drove = _phrases(_cond_leaves(rule.get("when"), TRUE, engine, facts), display, facts)
            text = f"The parent said {_and(drove)}." if drove else "The answers match this rule."
            reasons.append(
                {
                    "title": plain,
                    "text": text,
                    "page": page,
                    "colour": f.colour,
                    "certain": True,
                    "clinical": f.name.replace("_", " ").title(),
                }
            )
        elif not settled_now:
            unknown = _cond_leaves(rule.get("when"), UNKNOWN, engine, facts)
            unsure = [c for c in unknown if _asked(c, engine, facts)]
            unasked = [c for c in unknown if c not in unsure]
            bits = []
            if unsure:
                bits.append("the parent was not sure whether " + _and(_phrases(unsure, display, facts)))
            if unasked:
                bits.append("it is not yet known whether " + _and(_phrases(unasked, display, facts)))
            cautious.append(
                {
                    "title": plain,
                    "text": (_and(bits)[:1].upper() + _and(bits)[1:] + ". " if bits else "")
                    + "Rather than risk missing it, the chatbot treats it as possible.",
                    "page": page,
                    "colour": f.colour,
                    "clinical": f.name.replace("_", " ").title(),
                }
            )

    # A finding resting on a check the parent did themselves.
    shaky = []
    low = engine.confidence_map.get("low_threshold", 0.0)
    for f in result.findings:
        if f.colour == result.colour and f.colour != "green" and f.confidence < low:
            shaky += [sign_phrase.get(w, w.replace("_", " ")) for w in f.weak_signs]

    # --- what the parent told us ------------------------------------------
    answers = []
    order = list(engine.signs)
    for name in sorted(facts, key=lambda n: order.index(n) if n in order else 999):
        spec = engine.signs.get(name)
        if not spec or name == "age_months":
            continue
        answers.append(
            {
                "question": " ".join(spec.get("question", "").split()),
                "answer": _answer_word(spec, facts[name]),
                "present": bool(facts[name]) if spec.get("type") == "bool" and facts[name] is not None else None,
                "how": how.get(sources.get(name, ""), ""),
                "less_certain": sources.get(name) == "asked_coached",
                "quote": evidence.get(name, ""),
            }
        )

    headline_text = _TIER_PLAIN[result.colour]
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    if result.colour == "green" and "not_covered" in engine.rules and all(facts.get(g) is False for g in gates):
        headline_text = engine.rules["not_covered"]["header"]
    settled = any(f.colour == "pink" and f.certain for f in result.findings)
    if settled:
        # Once an emergency is certain the assistant stops asking, so an
        # unasked area is not a gap - it could not have changed anything.
        for row in areas.values():
            if row["status"] in ("waiting", "open", "asking"):
                row.update(status="skipped", text="Not needed - the outcome was already clear")
    spec = engine.signs.get(pending) if pending else None
    return {
        "headline": {
            "colour": result.colour,
            "text": headline_text,
            "finished": finished,
            "settled": settled,
        },
        "age": facts.get("age_months"),
        "areas": list(areas.values()),
        "reasons": reasons,
        "cautious": cautious,
        "shaky": sorted(set(shaky)),
        "answers": answers,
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


def _asked(cond, engine, facts) -> bool:
    """Whether a leaf was asked and answered "not sure", as opposed to
    never asked at all."""
    if isinstance(cond, str):
        return cond in facts
    if isinstance(cond, dict):
        if "is" in cond:
            return cond["is"] in facts
        if "ref" in cond:
            body = engine.rules.get("derived", {}).get(cond["ref"], {})
            return body.get("from") in facts
        for op in ("gt", "gte", "lt", "lte"):
            if op in cond:
                return cond[op][0] in facts
    return False


def _flat_signs(cond, engine) -> list[str]:
    """Every sign a condition can depend on, through derived signs too."""
    if isinstance(cond, str):
        return [cond] if cond in engine.signs else []
    if not isinstance(cond, dict):
        return []
    if "ref" in cond:
        d = engine.rules.get("derived", {}).get(cond["ref"], {})
        if "from" in d:
            return [d["from"]]
        return _flat_signs(d, engine)
    if "is" in cond:
        return [cond["is"]]
    for op in ("gt", "gte", "lt", "lte"):
        if op in cond:
            return [cond[op][0]]
    out = []
    for k in _children(cond):
        out += _flat_signs(k, engine)
    return out
