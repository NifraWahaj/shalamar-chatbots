"""
Measles questions are asked of every child with fever, as the booklet does (IMNCI p.7)
whether or not the parent mentioned measles or a rash. Measles on its own
is green, as in the booklet. No travel question: Lahore is high malaria risk.

    uv run pytest tests/features/test_opened_by_words.py
"""

from helpers import CH, born, e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

MEASLES = {"measles_within_3_months", "measles_rash"}


def play(conv, store, phone, opening, answers):
    """Run a check from `opening`, answering yes to `answers` and no (or a number) to
    everything else. Returns every question asked, and the last replies."""
    store.register_child(store.household_for("phone", phone), "Sana", dob=born(48))
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    out = conv.handle(CH, phone, opening)
    asked = []
    for _ in range(60):
        st = store.get_conversation(CH, phone)
        if st["stage"] == "done":
            break
        if st["stage"] == "immunisation":
            out = conv.handle(CH, phone, "yes")
            continue
        sign = st["pending"]
        asked.append(sign)
        spec = e.signs[sign]
        if spec.get("unit") == "temperature":
            reply = "no"
        elif spec["type"] == "number":
            # Inside whatever range the question takes. A flat "2" used to do, until a breath
            # count below 10 became an emergency that ends the check (test_out_of_range.py).
            lo, _hi = spec.get("range", (0, 10))
            reply = str(int(lo) + 2)
        else:
            present = sign in answers
            reply = "yes" if present == (spec.get("polarity", "yes") == "yes") else "no"
        out = conv.handle(CH, phone, reply)
    return asked, out


def test_measles_asked_for_every_fever(check, tmp_path):
    store = SQLiteStore(tmp_path / "m.db")
    conv = Conversation(e, store, require_enrolment=False)
    asked, _ = play(conv, store, "923000008001", "she has a fever", {"fever"})
    check("fever alone: the measles questions are asked", set(asked) >= MEASLES, True)
    check("no travel question", "travel_outside_lahore" in asked, False)
    asked, _ = play(conv, store, "923000008002", "she has a cough", {"cough_or_difficult_breathing"})
    check("no fever: no measles questions", MEASLES & set(asked), set())


def test_measles_alone_is_green(check, tmp_path):
    store = SQLiteStore(tmp_path / "g.db")
    conv = Conversation(e, store, require_enrolment=False)
    _, out = play(conv, store, "923000008003", "she has a fever", {"fever", "measles_within_3_months"})
    found = e.classify(
        {"age_months": 36, "fever": True, "measles_within_3_months": True, "clouding_of_cornea": False,
         "mouth_ulcers": False, "pus_from_eye": False}
    )  # fmt: skip
    check(
        "measles on its own: green in the rules", [f.colour for f in found.findings if f.name == "MEASLES"], ["green"]
    )
    result = next(r for r in out if r.kind == "result") if any(r.kind == "result" for r in out) else None
    check("no 'next few days' line on any result", "next few days" in str(result.data if result else ""), False)
