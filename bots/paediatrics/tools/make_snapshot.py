"""
Snapshot of the rules' answers for about 2,000 machine-made children: every sign alone, every
sign "not sure", every pair of signs, and every numeric cut-off, at several ages.

    python3 bots/paediatrics/tools/make_snapshot.py            -> show what changed since the saved snapshot
    python3 bots/paediatrics/tools/make_snapshot.py --update   -> save the current answers as the snapshot

tests/test_snapshot.py fails when any answer differs from the saved snapshot. That is not a
judgement that the new answer is wrong - only that something changed. After an intended rule
change, check the list of changed children, then save a new snapshot with --update.
Not clinical evidence: the children are generated, not written from the booklet.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.rules.questions import collect_signs

SNAPSHOT = Path(__file__).resolve().parents[1] / "tests" / "data" / "snapshot.json"
AGES = [1, 2.5, 4, 8, 14, 30, 50]
NUMBERS = {
    "breaths_per_minute": 30,
    "cough_duration_days": 2,
    "diarrhoea_duration_days": 2,
    "fever_duration_days": 2,
    "ear_discharge_days": 2,
    "temperature_f": None,
}


def _gates(engine) -> dict:
    """The opening question each sign sits behind (cough, diarrhoea, fever, ear)."""
    gate_signs = {m["gated_by"] for m in engine.modules if m.get("gated_by")}
    out: dict[str, str] = {}
    for m in engine.modules:
        if m.get("gated_by"):
            for c in m["classifications"]:
                for s in collect_signs(c["when"], engine):
                    if s not in gate_signs:  # an opening question is never behind another
                        out.setdefault(s, m["gated_by"])
    return out


def children(engine) -> dict[str, dict]:
    bools = [s for s, spec in engine.signs.items() if spec["type"] == "bool"]
    gates = _gates(engine)
    base = dict.fromkeys(bools, False) | NUMBERS

    def child(age, **change):
        facts = dict(base, age_months=age)
        for s in change:
            if s in gates:
                facts[gates[s]] = True
        return facts | change

    kids = {}
    for age in AGES:
        kids[f"age {age}: nothing"] = child(age)
        for s in bools:
            kids[f"age {age}: {s}"] = child(age, **{s: True})
            kids[f"age {age}: {s} not sure"] = child(age, **{s: None})
    for a, b in itertools.combinations(bools, 2):
        kids[f"age 30: {a} + {b}"] = child(30, **{a: True, b: True})
    for age in (8, 14, 30):
        for n in (39, 40, 41, 49, 50, 51):
            kids[f"age {age}: breaths {n}"] = child(age, cough_or_difficult_breathing=True, breaths_per_minute=n)
    for sign, values in {
        "cough_duration_days": (13, 14, 15),
        "diarrhoea_duration_days": (13, 14, 15),
        "fever_duration_days": (4, 5, 7, 8),
        "ear_discharge_days": (13, 14, 15),
    }.items():
        gate = gates[sign]
        for v in values:
            kids[f"age 30: {sign} {v}"] = child(30, **{gate: True, sign: v})
            if sign == "fever_duration_days":
                kids[f"age 30: fever every day {v} days"] = child(
                    30, fever=True, fever_duration_days=v, fever_every_day=True
                )
    for age in (2.5, 4, 8, 30):
        for t in (99.4, 99.5, 100.2, 100.4, 102.0, 102.2):
            kids[f"age {age}: temperature {t}"] = child(age, fever=True, temperature_f=t)
    return kids


def answers(engine=None) -> dict[str, str]:
    engine = engine or Engine()
    out = {}
    for name, facts in children(engine).items():
        r = engine.classify(facts)
        out[name] = f"{r.colour} | " + ", ".join(sorted(f.name for f in r.findings))
    return out


def differences(now: dict, saved: dict) -> list[str]:
    diff = [
        f"{k}: was {saved.get(k, '(new)')}, now {now.get(k, '(gone)')}"
        for k in sorted(set(now) | set(saved))
        if now.get(k) != saved.get(k)
    ]
    return diff


def main() -> int:
    now = answers()
    if "--update" in sys.argv:
        SNAPSHOT.write_text(json.dumps(now, indent=0, sort_keys=True), encoding="utf-8")
        print(f"Saved the answers for {len(now)} children to {SNAPSHOT}")
        return 0
    saved = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.exists() else {}
    diff = differences(now, saved)
    for line in diff[:200]:
        print(" ", line)
    print(f"\n{len(now)} children, {len(diff)} changed since the saved snapshot.")
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
