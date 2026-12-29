"""
Walking the rulebook: which question is still needed (needed_questions), which
signs a condition rests on (collect_signs), and the token every button carries
so a tap on an old question is never read as an answer to the current one
(state_token).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from typing import Any

from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.logic import FALSE, TRUE, UNKNOWN, Condition, Facts


def question_text(engine: Engine, sign_id: str) -> str:
    return " ".join(engine.signs[sign_id]["question"].split())


def needed_questions(engine: Engine, facts: Facts) -> Iterator[tuple[str, str]]:
    """Walk the rulebook and yield (module_id, sign) pairs still needed.

    Within a module only rows that are still undecided are asked about, in
    order, and once a row holds the module is settled: so a measles
    complication is not asked about when there is no measles, and a
    dengue sign is not asked once an earlier row has already decided."""
    for module in engine.modules:
        if module["id"] == "age_scope":
            continue
        gate = module.get("gated_by")
        if gate:
            if gate not in facts and engine.signs.get(gate, {}).get("asked") is False:
                continue  # an area only the parent's words open, and they did not
            # A measurement asked before the area's opening question (the temperature, before fever).
            if gate not in facts and (first := _beside(engine, facts, "ask_before", gate)):
                yield module["id"], first
                return
            if gate not in facts:
                yield module["id"], gate
                return
            if facts[gate] is False:
                continue  # "not sure" still goes through the area's questions
            # An answer no rule needs (any vomiting, with diarrhoea), asked once its area applies.
            if extra := _beside(engine, facts, "ask_after", gate):
                yield module["id"], extra
                return
        for classification in module["classifications"]:
            verdict = engine.evaluate(classification["when"], facts)
            if verdict == TRUE:
                break
            if verdict == FALSE:
                continue
            for sign_id in collect_signs(classification["when"], engine, facts=facts):
                if sign_id in facts or sign_id not in engine.signs:
                    continue
                yield module["id"], sign_id
                return


def _beside(engine: Engine, facts: Facts, when: str, gate: str) -> str | None:
    """The sign still to ask that the rulebook puts beside this opening question (`ask_before`, `ask_after`)."""
    return next((s for s, spec in engine.signs.items() if spec.get(when) == gate and s not in facts), None)


def collect_signs(
    cond: Condition, engine: Engine, out: list[str] | None = None, facts: Facts | None = None
) -> list[str]:
    """The signs a condition depends on. Given the answers so far, only the parts still
    undecided: once "ear discharge" is no, "discharge for 14 days" is already false, so
    how many days it has drained is not asked."""
    out = [] if out is None else out
    if facts is not None and not isinstance(cond, str) and engine.evaluate(cond, facts) != UNKNOWN:
        return out
    if isinstance(cond, str) and cond in engine.signs:
        if cond not in out:
            out.append(cond)
        return out
    for part in _parts(cond, engine):
        collect_signs(part, engine, out, facts)
    return out


def _parts(cond: Condition, engine: Engine) -> list[Condition]:
    """What a condition is made of, one level down."""
    if isinstance(cond, str):
        return [engine.derived[cond]] if cond in engine.derived else []
    parts: list[Condition] = []
    for key, val in cond.items():
        if key in ("is", "not"):
            parts.append(val)
        elif key == "ref":
            spec = engine.derived.get(val, {})
            parts.append(spec.get("from", spec))  # a threshold (fast breathing) rests on what it measures
        elif key in ("any_of", "all_of", "of"):
            parts += val
        elif key in ("gt", "gte", "lt", "lte"):
            parts.append(val[0])
    return parts


def state_token(state: Mapping[str, Any] | None) -> str:
    """A short name for the question this family is looking at now.

    WhatsApp buttons stay tappable for ever. A parent who scrolled up and tapped an answer to a
    question we had long since moved past had it read as the answer to the question on screen
    now - and because a choice's buttons sent their position rather than their name, an old
    "Yes" could land as the first option of a different question entirely and change the result
    with no sign that anything had gone wrong. For example, Yes then No tapped on the same old
    "Is this about jane (6 months)?" message would both be taken.

    So every button we send carries the state it was sent for, and a tap whose token no longer
    matches is not an answer (whatsapp.py). Worked out from the state rather than stored: it
    needs no column, it survives a restart, and it changes exactly when the question changes -
    the stage, the sign being asked, the child, or the assessment.
    """
    s = state or {}
    parts = (
        str(s.get("stage") or ""),
        str(s.get("pending") or ""),
        str(s.get("child_id") or ""),
        str(s.get("assessment_id") or ""),
    )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:8]
