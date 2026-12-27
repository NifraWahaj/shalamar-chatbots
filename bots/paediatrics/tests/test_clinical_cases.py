"""Clinical cases: invented sick children (tests/data/clinical_cases.yaml) played through the
real conversation, each checked against the colour it must give now. The booklet's own answer
is written in each case; where the two differ, `awaiting` names the open decision."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

from shalamar import clock
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.reading.ages import parse_age
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CASES = yaml.safe_load((Path(__file__).parent / "data" / "clinical_cases.yaml").read_text(encoding="utf-8"))["cases"]
RESULTS: dict = {}


def reply_for(spec: dict, sign: str, answers: dict) -> str:
    """What the parent types for this question."""
    if sign in answers:
        v = answers[sign]
        if v is None:
            return "not sure"
        if isinstance(v, bool):
            yes = v if spec.get("polarity", "yes") == "yes" else not v
            return "yes" if yes else "no"
        return str(v)
    if spec.get("unit") == "temperature":
        return "not sure"  # not measured
    if spec["type"] == "number":
        return "30" if sign == "breaths_per_minute" else "2"
    absent_yes = spec.get("polarity", "yes") != "yes"  # the sign absent
    return "yes" if absent_yes else "no"


AFTER_RESULT = {"immunisation": "yes", "profile:vaccine2w": "no", "profile:weight": "skip", "profile:height": "skip"}


def play(conv: Conversation, store: SQLiteStore, case: dict) -> dict:
    """Play one case to its end. Returns what happened."""
    phone = f"92399{case['id']:07d}"
    months = parse_age(case["child"]["age"]).months
    if months is None:
        raise ValueError(f"case {case['id']}: cannot read the age {case['child']['age']!r}")
    dob = (clock.today() - timedelta(days=round(months * 30.4375))).isoformat()
    store.register_child(store.household_for("phone", phone), case["child"]["name"], dob=dob)
    conv.greeting("whatsapp", phone)
    conv.handle("whatsapp", phone, "yes")  # "Is this about <child>?"
    conv.handle("whatsapp", phone, case["first_message"])
    if (store.get_conversation("whatsapp", phone) or {}).get("stage") == "harm_check":
        # "Swallowed anything harmful, or hurt?", asked when the words name nothing it checks:
        # none of these cases is a poisoning or an injury.
        conv.handle("whatsapp", phone, "no")
    answers = case.get("answers") or {}
    for _ in range(90):
        st = store.get_conversation("whatsapp", phone)
        if st is None or st["stage"] != "asking" or not st.get("pending"):
            break
        sign = st["pending"]
        conv.handle("whatsapp", phone, reply_for(conv.engine.signs[sign], sign, answers))
    for _ in range(6):  # the vaccine questions, just before the result
        st = store.get_conversation("whatsapp", phone)
        if not st:
            break
        key = st["stage"] if st["stage"] == "immunisation" else st.get("pending")
        if key not in AFTER_RESULT:
            break
        conv.handle("whatsapp", phone, AFTER_RESULT[key])
    st = store.get_conversation("whatsapp", phone)
    aid = st["assessment_id"] if st else None
    msgs = store.messages(aid) if aid else []
    result = next((m for m in reversed(msgs) if m["kind"] == "result"), None)
    if aid is None:  # an emergency phrase ends it at once
        msgs = list(store.db.execute("SELECT * FROM message WHERE sender_id=? ORDER BY id", (phone,)).fetchall())
        msgs = [dict(m) | {"data": json.loads(m["data"] or "{}")} for m in msgs]
        result = next((m for m in reversed(msgs) if m["kind"] == "result"), None)
    rows = (
        store.db.execute("SELECT name, colour, certain FROM finding WHERE assessment_id=?", (aid,)).fetchall()
        if aid
        else []
    )
    settled = any(r["colour"] == "pink" and r["certain"] for r in rows)
    shown = [(r["name"], bool(r["certain"])) for r in rows if r["certain"] or not settled]
    colour = ((result or {}).get("data") or {}).get("colour")
    return {
        "case": case,
        "messages": msgs,
        "colour": colour,
        "shown": shown,
        "settled": settled,
        "passed": colour == case["expect"],
        "agrees_with_booklet": colour == case["booklet"]["colour"],
    }


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    if not RESULTS:
        with SQLiteStore(tmp_path_factory.mktemp("cases") / "cases.db") as store:
            conv = Conversation(Engine(), store, require_enrolment=False)
            RESULTS.update({c["id"]: play(conv, store, c) for c in CASES})
    return RESULTS


@pytest.mark.parametrize("case", CASES, ids=[f"{c['id']:02d}" for c in CASES])
def test_clinical_case(case, results):
    r = results[case["id"]]
    note = f"\nawaiting: {case['awaiting']}" if case.get("awaiting") else ""
    assert r["colour"] == case["expect"], (
        f"{case['title']}: expected {case['expect']}, got {r['colour']} "
        f"(booklet p.{case['booklet']['page']}: {case['booklet']['classification']}){note}"
    )


def test_every_difference_from_the_booklet_is_explained():
    """Where a case expects something other than the booklet, it must say why."""
    unexplained = [c["id"] for c in CASES if c["expect"] != c["booklet"]["colour"] and not c.get("awaiting")]
    assert not unexplained, f"cases that differ from the booklet with no reason given: {unexplained}"
