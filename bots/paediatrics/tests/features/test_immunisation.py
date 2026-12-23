"""Immunisation: asked just before a home-care or seen-today result, and never part of it.

    uv run pytest tests/features/test_immunisation.py

IMNCI p.11 checks immunisation status, and it does not change how urgently the child is seen.
the vaccine questions come just before the result (home care or
seen today); what the answer means is said with the result. What matters most here is the
negative: the outcome is identical whatever the answer, a reply that is not yes or no never
holds the result back, and a family sent to emergency is not asked about vaccines at all.
"""

from helpers import e, run_to_outcome

from shalamar_paediatrics.conversation import Conversation, _vaccines_due
from shalamar_paediatrics.store import SQLiteStore

CH = "web"


def asked(out):
    return next((x for x in out if x.kind == "question" and "vaccine" in x.text), None)


def to_vaccines(conv, who, answers):
    """Drive a conversation up to the vaccine question (or the result, if none is asked)."""
    conv.greeting(CH, who)
    conv.handle(CH, who, "my child is unwell")
    conv.handle(CH, who, "Sara")
    out = conv.handle(CH, who, "3 years")
    if conv.store.get_conversation(CH, who)["stage"] == "opening":
        out = conv.handle(CH, who, "she is unwell")
    if conv.store.get_conversation(CH, who)["stage"] == "harm_check":
        out = conv.handle(CH, who, "no")  # not swallowed anything harmful, not hurt
    for _ in range(40):
        st = conv.store.get_conversation(CH, who)
        if st["stage"] != "asking":
            return out
        spec = e.signs[st["pending"]]
        value = answers.get(
            st["pending"], (30 if st["pending"] == "breaths_per_minute" else 2) if spec["type"] == "number" else False
        )
        if isinstance(value, bool):
            value = "yes" if value == (spec.get("polarity", "yes") == "yes") else "no"
        out = conv.handle(CH, who, str(value))
    raise AssertionError("did not finish")


def test_immunisation(check, tmp_path):

    block = e.rules["immunisation"]
    check(
        "a 3-month-old is due birth to 14 weeks",
        [d["when"] for d in _vaccines_due(block, 3.5)],
        ["birth", "6 weeks", "10 weeks", "14 weeks"],
    )
    check("a 3-year-old is due all of them", len(_vaccines_due(block, 36)), len(block["schedule"]))

    conv = Conversation(e, SQLiteStore(tmp_path / "imm.db"), require_enrolment=False)

    # Home care: asked just before the result; the answer changes nothing about it.
    out = to_vaccines(conv, "a", {})
    q = asked(out)
    check("home care is asked about vaccines", q is not None, True)
    check("the question names the child and the doses", "Sara" in q.text and "15 months" in q.text, True)
    check("before the result", any(x.kind == "result" for x in out), False)
    reply = conv.handle(CH, "a", "no")
    kinds = [x.kind for x in reply]
    check("then the result straight away", kinds[0], "result")
    check("with the catch-up advice after it", any("vaccination card" in (x.text or "") for x in reply), True)
    check(
        "then the vitamin A and deworming reminder (IMNCI p.11)",
        any("vitamin A" in (x.text or "") and "deworming" in (x.text or "") for x in reply),
        True,
    )
    check(
        "and nothing about the child's profile after it",
        (conv.store.get_conversation(CH, "a")["stage"], any("profile" in (x.text or "") for x in reply)),
        ("done", False),
    )
    rec = conv.store.history(conv.store.get_conversation(CH, "a")["child_id"])[0]
    check("the answer is on the record", rec.facts.get("immunisation_up_to_date"), False)
    same = run_to_outcome(conv, "a2", {})
    check(
        "the outcome is the same as with a yes",
        rec.colour,
        next(x for x in same if x.kind == "result").data["colour"],
    )

    # Emergency: not asked, and the result is not held back.
    out = to_vaccines(conv, "b", {"unable_to_drink": True})
    check("an emergency is not asked about vaccines", asked(out), None)
    check("the emergency result comes at once", any(x.kind == "result" for x in out), True)
    check("no reminder after an emergency", any("vitamin A" in (x.text or "") for x in out), False)

    # Up to date, then a second assessment: not asked again.
    to_vaccines(conv, "c", {})
    reply = conv.handle(CH, "c", "yes")
    check("a yes is acknowledged with the result", any((x.text or "").startswith("Good") for x in reply), True)
    out = to_vaccines(conv, "c", {})
    check("up to date is not asked again at the same age", asked(out), None)
    check(
        "without the vaccine question, the result and the reminder come at once",
        (
            any(x.kind == "result" for x in out),
            any(x.kind == "advice" and "vitamin A" in (x.text or "") for x in out),
        ),
        (True, True),
    )

    # A reply that is not yes or no: nothing recorded, and the result still comes.
    to_vaccines(conv, "d", {})
    reply = conv.handle(CH, "d", "thanks")
    check("the result is not held back", any(x.kind == "result" for x in reply), True)
    check(
        "and nothing is recorded",
        "immunisation_up_to_date" in conv._facts(conv.store.get_conversation(CH, "d")["assessment_id"]),
        False,
    )
