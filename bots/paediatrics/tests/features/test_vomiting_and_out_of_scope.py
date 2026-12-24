"""
Vomiting everything, one question, and the out-of-scope line.

    uv run pytest tests/features/test_vomiting_and_out_of_scope.py

"Does your child vomit up everything, even water?" is one question: yes is the danger sign, and
the child is sent to emergency (it was two questions, and a yes was missed).

When the parent's first message names a problem the guideline does not cover (a headache,
jaundice, itching), they are told at once that the chatbot cannot assess it. The result
no longer repeats it with "seen today": the last question, "Is anything else worrying you?",
covers it.
"""

from helpers import e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.reading.symptoms import _out_of_scope_quote
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"


def run(conv, phone, first, yes=(), no_answer=None):
    """Play a check: the first message, then 'yes' for the signs in `yes`, 'no' for the rest.
    Returns every reply."""
    store = conv.store
    out = conv.handle(CH, phone, "hi")
    out += conv.handle(CH, phone, "Yes")  # is this about <child>?
    out += conv.handle(CH, phone, first)
    for _ in range(60):
        state = store.get_conversation(CH, phone) or {}
        if state.get("stage") == "immunisation":
            out += conv.handle(CH, phone, "yes")
            continue
        if state.get("stage") != "asking":
            break
        sign = state["pending"]
        spec = conv.engine.signs[sign]
        if sign == no_answer:
            reply = "no"
        elif spec["type"] == "number":
            reply = "30" if sign == "breaths_per_minute" else "no" if spec.get("unit") == "temperature" else "2"
        else:
            present = sign in yes
            reply = "yes" if present == (spec.get("polarity", "yes") == "yes") else "no"
        out += conv.handle(CH, phone, reply)
    return out


def colour(replies):
    return next((r.data.get("colour") for r in replies if r.kind == "result"), None)


def test_vomiting_is_one_question(check, tmp_path):
    conv = Conversation(e, SQLiteStore(tmp_path / "v.db"), require_enrolment=False)
    home = conv.store.household_for(CH, "923000005001")
    conv.store.register_child(home, "Ali", dob="2023-01-01")
    home2 = conv.store.household_for(CH, "923000005002")
    conv.store.register_child(home2, "Sara", dob="2023-01-01")

    vomits = run(conv, "923000005001", "she is vomiting", yes={"vomits_everything"})
    check("yes to vomiting everything: emergency", colour(vomits), "pink")
    asked = [r.text for r in vomits if r.kind in ("question", "choice")]
    check("asked once", sum("vomit up everything" in t for t in asked), 1)
    check("and nothing after it about keeping a feed down", any("kept down" in t for t in asked), False)
    fine = run(conv, "923000005002", "she is vomiting", yes=set())
    check("no: not an emergency", colour(fine) != "pink", True)


def test_out_of_scope_named_back(check, tmp_path):
    check(
        "an injury is found", _out_of_scope_quote("she fell off the bed. arm swollen", ["fell"]), "she fell off the bed"
    )
    check("whole words only", _out_of_scope_quote("such a cute baby", ["cut"]), None)
    check("nothing outside the guideline: no line", _out_of_scope_quote("fever and cough", ["burn"]), None)

    conv = Conversation(e, SQLiteStore(tmp_path / "o.db"), require_enrolment=False)
    home = conv.store.household_for(CH, "923000005003")
    conv.store.register_child(home, "Musa", dob="2023-01-01")
    out = run(
        conv,
        "923000005003",
        "he has a cough and a headache",
        yes={"cough_or_difficult_breathing"},
    )
    lines = " ".join(r.text or "" for r in out)
    check("told at once", 'cannot assess "he has a cough and a headache"' in lines, True)
    check(
        "and not again with the result: the last question covers it ",
        "You also told us about" in lines,
        False,
    )

    # An injury in the first message is an emergency at once: tests in
    # test_emergency_words.py.


def test_urdu_opening_words_are_about_health(check):
    """A parent who describes the problem in Roman Urdu or Urdu is not told "I can only help with
    ...'s health" (for example "bachay ko dast lag gaye hain"). Only whether the message is about
    health: the words never answer a question."""
    from shalamar.typed import _tidy
    from shalamar_paediatrics.reading.symptoms import _HEALTH_WORDS

    for text in ["bachay ko dast lag gaye hain", "usay bukhar hai", "khansi aur saans", "بچے کو دست لگ گئے ہیں"]:
        check(f"{text!r} is about health", bool(_HEALTH_WORDS.search(_tidy(text))), True)
    for text in ["its raining today", "hello how are you", "kal match hai"]:
        check(f"{text!r} is not", bool(_HEALTH_WORDS.search(_tidy(text))), False)
