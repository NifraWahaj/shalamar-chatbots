"""A child who swallowed or drank something harmful is never triaged as an ordinary illness.

    uv run pytest tests/features/test_harm_check.py

1. Poisoning words in the parent's first message (kerosene, bleach, tablets, mitti ka tel...) are
   an emergency at once, as an injury is.
2. When the parent's words name nothing the chatbot checks for, it first asks whether the child
   swallowed something harmful or was hurt. Yes, or unclear twice, is an emergency.
3. When a problem the chatbot cannot assess was named and nothing else is found, the result
   says to come today, as the parent was told at the start.
"""

from helpers import CH, e

from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

HARM = e.rules["harm_check"]["question"]


def _start(tmp_path, first: str, who: str = "923000005555"):
    store = SQLiteStore(tmp_path / f"{who}.db")
    conv = Conversation(e, store, require_enrolment=False)
    conv.greeting(CH, who)
    conv.handle(CH, who, first)
    conv.handle(CH, who, "Sara")
    return conv, store, conv.handle(CH, who, "3 years")


def _kind(out) -> str:
    if any(r.kind == "result" for r in out):
        return "emergency"
    if any(r.kind == "question" and r.text == HARM for r in out):
        return "asked"
    return "questions"


def test_poisoning_words_are_an_emergency(check, tmp_path):
    """Found by testing "drank kerosene": it used to go through the ordinary questions."""
    for i, said in enumerate(
        [
            "my child drank kerosene",
            "bachay ne mitti ka tel pee liya",
            "he drank bleach",
            "he ate my tablets",
            "she swallowed too many pills",
            "bachay ne galti se dawai pee li",
            "بچے نے مٹی کا تیل پی لیا",
            "child drank poison",
        ]
    ):
        _, _, out = _start(tmp_path, said, f"92300000{i:04d}")
        check(f"{said!r}: emergency at once", _kind(out), "emergency")


def test_ordinary_words_are_not(check, tmp_path):
    """ "He took his medicine" is not a poisoning, and named symptoms need no extra question."""
    for i, said in enumerate(
        [
            "he took his medicine but still has fever",
            "bachay ko dast lag gaye",
            "bukhar hai",
            "he has a cough",
            "my child has a rash",
            "بچے کو بخار ہے",
        ]
    ):
        _, _, out = _start(tmp_path, said, f"92300001{i:04d}")
        check(f"{said!r}: straight to the questions", _kind(out), "questions")


def test_nothing_recognised_asks_first(check, tmp_path):
    conv, store, out = _start(tmp_path, "my child is unwell", "923000002001")
    check("nothing it checks for named: asked first", _kind(out), "asked")
    check("yes: an emergency", _kind(conv.handle(CH, "923000002001", "yes")), "emergency")
    check(
        "staff are alerted",
        any("harmful" in a["title"] for a in store.alerts()),
        True,
    )

    conv, _, _ = _start(tmp_path, "my child is unwell", "923000002002")
    check("no: the questions", _kind(conv.handle(CH, "923000002002", "no")), "questions")

    conv, _, _ = _start(tmp_path, "my child is unwell", "923000002003")
    again = conv.handle(CH, "923000002003", "hmm")
    check("unclear: asked again", _kind(again), "asked")
    check("unclear twice: the safe answer, an emergency", _kind(conv.handle(CH, "923000002003", "hmm")), "emergency")


def test_named_problem_nothing_found_says_come_today(check, tmp_path):
    """The parent was told at once to come today; the result must not then say "if you are
    worried" (it read as optional)."""
    who = "923000003001"
    conv, _, out = _start(tmp_path, "he has jaundice", who)
    check("told at once", any(r.kind == "advice" and "jaundice" in r.text for r in out), True)
    for _ in range(40):
        if any(r.kind == "result" for r in out):
            break
        asked = " ".join(r.text or "" for r in out if r.kind == "question")
        # No danger sign and no symptom: "yes" only to being able to drink.
        out = conv.handle(CH, who, "yes" if "drink" in asked else "30" if "breaths" in asked else "no")
    result = next(r for r in out if r.kind == "result")
    check(
        "the result keeps it: come today",
        ("he has jaundice" in result.data["action"], "today" in result.data["action"]),
        (True, True),
    )
    check("not 'if you are worried'", "If you are worried" in result.data["action"], False)


def test_an_emergency_told_at_once_closes_the_case_as_an_emergency(check, tmp_path):
    """Found when reseeding the demo: an injury in the first message (and the harm check's yes)
    left the case "in progress" on the staff pages for good, with no outcome."""
    for i, steps in enumerate([["she fell off the bed"], ["my child drank kerosene"], ["my child is unwell", "yes"]]):
        store = SQLiteStore(tmp_path / f"close{i}.db")
        conv = Conversation(e, store, require_enrolment=False)
        who = f"92300000{i}444"
        store.register_child(store.household_for("phone", who), "Sana", dob="2023-01-01")
        conv.greeting(CH, who)
        conv.handle(CH, who, "yes")
        for said in steps:
            conv.handle(CH, who, said)
        rows = [tuple(r) for r in store.db.execute("SELECT state, colour FROM assessment")]
        check(f"{steps[0]!r}: the case is an emergency, not in progress", rows, [("complete", "pink")])
