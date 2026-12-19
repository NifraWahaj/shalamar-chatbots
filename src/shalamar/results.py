"""
The outcome as the family sees it: the result message in the agreed order
(format_result, personal_result), why it came out that way in plain words
(why_signs), the booklet's home-care and return advice, and what a family that
cannot get there can do until they are seen (cannot_attend_text).

Pulled out of conversation.py; it re-exports these names.
"""

from __future__ import annotations

from datetime import datetime

from shalamar import checkins as chk
from shalamar import clock
from shalamar.replies import Reply


def _day(when: datetime) -> str:
    """A stored moment as a family reads it: its date in Pakistan time ("25 Oct 2025")."""
    when = clock.local(when)
    return f"{when.day} {when:%b %Y}"


def cannot_attend_text(result, engine, facts=None) -> str | None:
    """The guideline's caregiver steps for this outcome, as one message.

    Most urgent first: when to go to emergency straight away (the booklet's
    "return immediately" signs for this child), then the tier's lines (a line
    for younger children only when the child is that young), then any the
    booklet attaches to a classification found at that tier, then any closing
    line. A line shared by two findings is said once.
    """
    block = engine.rules.get("cannot_attend", {}).get(result.colour)
    if not block:
        return None
    lines = []
    if block.get("urgent"):
        signs = (return_advice(result, engine).get("advice") or {}).get("signs", [])
        if signs:
            joined = signs[0] if len(signs) == 1 else ", ".join(signs[:-1]) + " or " + signs[-1]
            lines.append(block["urgent"].format(signs=joined))
    age = (facts or {}).get("age_months")

    def fits(item) -> bool:
        """A line for younger (`under_months`) or older (`from_months`) children only. With
        no age on record the younger child's line is said, as before."""
        if age is None:
            return item.get("from_months") is None
        return (item.get("under_months") is None or age < item["under_months"]) and (
            item.get("from_months") is None or age >= item["from_months"]
        )

    lines += [item["text"] for item in block.get("all", []) if fits(item)]
    extra = block.get("by_classification", {})
    for finding in result.findings:
        if finding.colour != result.colour:
            continue
        for item in extra.get(finding.name, []):
            if fits(item) and item["text"] not in lines:
                lines.append(item["text"])
    lines += [item["text"] for item in block.get("closing", [])]
    head = [block["heading"], ""] if block.get("heading") else []
    return "\n".join([*head, *(f"- {line}" for line in lines)])


def _vaccines_due(block: dict, age_months) -> list[dict]:
    """The schedule entries a child of this age should already have had."""
    if age_months is None:
        return []
    return [d for d in block.get("schedule", []) if d["age_months"] <= age_months]


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# The outcome as the result headings name it, for "Last check 18 Nov: Clinic visit today."
_TIER_WORD = {"pink": "Emergency", "yellow": "Clinic visit today", "green": "Home care"}


def _tier_word(colour: str | None) -> str | None:
    return _TIER_WORD.get(colour, colour) if colour else colour


def _emergency_result(engine, name: str | None, why: list[str], extra: list[str] | None = None) -> Reply:
    """An emergency told at once (the parent's own words, an injury or poisoning, the harm check,
    a breathing count too low), in the same agreed layout as an emergency the questions find:
    the child's name, what to do, why, the contacts with the map pin, on the way, and the
    liability line. Before the child is named it says "your child"."""
    block = engine.rules["result"]
    who = name or "your child"
    data = {
        "colour": "pink",
        "header": block["headline"]["pink"].format(name=who),
        "emoji": block.get("emoji", {}).get("pink", ""),
        "todo": [block["todo"]["pink"].format(name=who), *(extra or [])],
        "why": None,  # families are not told why; the case records it for staff
        "action": engine.tiers["pink"]["action"],
        "on_the_way": {
            "heading": block["on_the_way"]["heading"],
            "steps": [s.format(name=who) for s in block["on_the_way"]["steps"]],
        },
        "footer": block.get("footer_emergency", block["footer"]),
        "reasons": [],
        "escalated": False,
        "emergency": True,
    }
    if block.get("location"):
        data["location"] = dict(block["location"])
    return Reply("result", data=data)


def not_covered(engine, facts: dict, result) -> bool:
    """Home care only because nothing the guideline asks about was present:
    no danger sign, and every main symptom answered no."""
    if result.colour != "green" or "not_covered" not in engine.rules:
        return False
    gates = [m["gated_by"] for m in engine.modules if m.get("gated_by")]
    # A never-asked area (measles, travel) the parent's words did not open counts as no.
    return all(facts.get(g, False if engine.signs[g].get("asked") is False else None) is False for g in gates)


def format_result(result, engine=None, facts=None) -> dict:
    low = 0.0
    if engine is not None:
        low = engine.confidence_map.get("low_threshold", 0.0)

    reasons = []
    for finding in result.findings:
        if finding.colour == "green" and result.colour != "green":
            continue
        conf = getattr(finding, "confidence", 1.0)
        weak = getattr(finding, "weak_signs", [])
        note = ""
        if conf < low and weak:
            readable = " and ".join(w.replace("_", " ") for w in weak)
            note = (
                f"This rests on {readable}, which asks you to check something "
                f"yourself. If you were unsure, it is worth checking again."
            )
        reasons.append(
            {
                "name": finding.name.replace("_", " ").lower(),
                "certain": finding.certain,
                "detail": "" if finding.certain else finding.reason,
                "confidence": round(conf, 2),
                "low_confidence": conf < low,
                "confidence_note": note,
            }
        )
    headers = {
        "pink": "Go to Shalamar emergency now",
        "yellow": "Your child should be seen at Shalamar OPD today",
        "green": "You can care for your child at home",
    }
    # `reasons` names classifications - pneumonia, some dehydration. Shown
    # to a family that is naming a condition, which is diagnosing, and the
    # assistant is explicitly not meant to do that, so it
    # stays in the result for the record and for clinical review, and the
    # renderers do not show it. `notes` is what a family may see: it says
    # which check was shaky without naming anything.
    notes = [r["confidence_note"] for r in reasons if r.get("confidence_note")]

    # For the family, "cautious on purpose" only when the result itself rests
    # on something that could not be ruled out - not when an unrelated
    # question was left unasked. The notes stay in the record for staff.
    deciding = [f for f in result.findings if f.colour == result.colour]
    cautious = bool(deciding) and not any(f.certain for f in deciding)
    return {
        "colour": result.colour,
        "header": headers[result.colour],
        "action": result.action,
        "reasons": reasons,
        "notes": notes,
        "escalated": result.escalated,
        "cautious": cautious,
        "home_care": home_care(result, engine, facts),
        **return_advice(result, engine),
    }


def home_care(result, engine=None, facts=None, *, any_outcome: bool = True) -> dict | None:
    """Steps from the booklet a parent can do at home (Plan A, a safe remedy
    for the throat, drying the ear), for the classifications found. Not with
    an emergency: that family is told to go now. `any_outcome=False` leaves out
    the steps given with every result (feeding by age), for a caller that gives its own."""
    if engine is None or result.colour == "pink":
        return None
    block = engine.rules.get("home_care", {})
    names = {f.name for f in result.findings if f.certain}
    steps = []
    for key, entry in block.get("by_classification", {}).items():
        wanted = entry.get("classifications", [key])
        if entry.get("any_outcome") and not any_outcome:
            continue
        if not entry.get("any_outcome") and not names.intersection(wanted):
            continue
        if entry.get("when") and engine.evaluate(entry["when"], facts or {}) != "TRUE":
            continue
        # Feeding advice that another step would contradict (`not_with`), or that only fits
        # alongside one (`only_with`).
        if names.intersection(entry.get("not_with", [])):
            continue
        if entry.get("only_with") and not names.intersection(entry["only_with"]):
            continue
        age = (facts or {}).get("age_months")
        for step in entry["steps"]:
            # A step for younger (`under_months`) or older (`from_months`) children only, as in
            # cannot_attend; with no age on record the younger child's step is given.
            if isinstance(step, dict):
                young, old = step.get("under_months"), step.get("from_months")
                if age is None:
                    if old is not None:
                        continue
                elif (young is not None and age >= young) or (old is not None and age < old):
                    continue
                step = step["text"]
            steps.append(step)
    return {"heading": block.get("heading", ""), "steps": steps} if steps else None


def _named(text: str, name: str) -> str:
    """A plain label about "the child" said about this child: "Ali vomits everything"."""
    t = text.replace("the child's", f"{name}'s").replace("the child", name)
    return t[:1].upper() + t[1:]


def why_signs(result, engine, facts: dict, name: str) -> list[str]:
    """Why this result, for the family: only the signs that were found, in plain words, never
    the name of a condition. From the classifications that decided the result."""
    labels = engine.rules.get("display", {})
    sign_l, derived_l, counts_l = labels.get("signs", {}), labels.get("derived", {}), labels.get("counts", {})
    out: list[str] = []

    def add(text: str) -> None:
        line = _named(text, name)
        if line not in out:
            out.append(line)

    def walk(cond) -> None:
        if isinstance(cond, str):
            if cond in engine.derived:
                if engine.evaluate(cond, facts) != "TRUE":
                    return
                spec = engine.derived[cond]
                if "age_thresholds" in spec and cond in derived_l:
                    add(derived_l[cond])  # fast breathing: the count against the age
                else:
                    walk(spec)
            elif facts.get(cond) is True and cond in sign_l:
                add(sign_l[cond])
            return
        if not isinstance(cond, dict):
            return
        for key, val in cond.items():
            if key in ("not", "always", "at_least"):
                continue
            if key == "ref":
                walk(val)
            elif key in ("any_of", "all_of", "of"):
                for c in val:
                    walk(c)
            elif key == "is":
                walk(val)
            elif key in ("gt", "gte", "lt", "lte") and val[0] in counts_l and engine.evaluate(cond, facts) == "TRUE":
                add(f"{counts_l[val[0]]} {facts.get(val[0])} days")

    by_name = {c["name"]: (m, c) for m in engine.modules for c in m["classifications"]}
    for finding in result.findings:
        if finding.colour != result.colour or not finding.certain or finding.name not in by_name:
            continue
        module, classification = by_name[finding.name]
        before = len(out)
        walk(classification["when"])
        gate = module.get("gated_by")
        if len(out) == before and gate and facts.get(gate) is True and gate in sign_l:
            add(sign_l[gate])  # decided by the area alone (fever: a malaria test today)
    return out


def personal_result(data: dict, result, engine, facts: dict, name: str | None) -> dict:
    """The result in the agreed order (rulebook `result`): the child's name in the headline,
    what to do, why, the steps until seen or at home, when to go to emergency at once, one
    timing line, the contacts, and that this is triage, not a diagnosis."""
    block = engine.rules.get("result")
    if not block or not name:
        return data
    colour = result.colour
    fill = lambda t: t.format(name=name)  # noqa: E731
    data["emoji"] = block.get("emoji", {}).get(colour, "")
    if colour in ("pink", "yellow") and block.get("location"):
        data["location"] = dict(block["location"])
    data["footer"] = block.get("footer_emergency", block["footer"]) if colour == "pink" else block["footer"]
    # Families are not told why: staff see the reasons on the case.
    data["why"] = None
    if colour == "pink":
        data["header"] = fill(block["headline"]["pink"])
        data["todo"] = [fill(block["todo"]["pink"])]
        data["on_the_way"] = {
            "heading": block["on_the_way"]["heading"],
            "steps": [fill(s) for s in block["on_the_way"]["steps"]],
        }
        data["go_now"] = block.get("go_now", "")
        return data
    if not data.get("not_covered"):
        data["header"] = fill(block["headline"][colour])
        if colour == "green":
            data["action"] = engine.tiers["yellow"]["action"]  # the contacts, as for seen today
    age = facts.get("age_months")
    if colour == "yellow":
        general = [
            fill(s["text"])
            for s in block.get("until_seen", [])
            if age is None or (age >= s.get("from_months", 0) and age < s.get("under_months", 10_000))
        ]
        specific = (home_care(result, engine, facts, any_outcome=False) or {}).get("steps", [])
        steps = general + [s for s in specific if s not in general]
        data["home_care"] = {"heading": block["care_heading"]["yellow"], "steps": steps} if steps else None
    elif data.get("home_care"):
        data["home_care"]["heading"] = block["care_heading"]["green"]
    if data.get("advice"):
        has = block.get("already_has", {})
        signs = [s for s in data["advice"]["signs"] if not (s in has and engine.evaluate(has[s], facts) == "TRUE")]
        data["advice"] = {"heading": fill(block["come_at_once"]), "signs": signs} if signs else None
    follow = data.get("follow_up")
    if follow and follow.get("lines"):
        # One timing line: the booklet's check-up day if it gives one, else the 72 hours.
        booked = [ln.replace("your child", name) for ln in follow["lines"][1:]]
        follow["lines"] = [" ".join(booked) if booked else fill(block["timing"])]
    return data


def return_advice(result, engine=None) -> dict:
    """What should bring the family back, and when.

    Not given with an immediate referral: a family being told to go to
    hospital now does not also need a list of reasons to come back later.
    Everyone else gets the warning signs, plus a follow-up interval where
    the guideline specifies one for their classification.
    """
    if engine is None or result.colour == "pink":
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
    lines = [block["no_better"]] if block.get("no_better") else []
    for days in chk.planned_visits(engine, result):
        if days > 3:
            lines.append(block["check_up_later"].format(days=days))
        else:
            lines.append(block["check_up_soon"].format(days=chk.days_text(days)))
    follow_up = {"lines": lines} if lines else None

    return {"advice": advice, "follow_up": follow_up}
