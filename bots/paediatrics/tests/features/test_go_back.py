"""A parent can take back a wrongly tapped answer.

    uv run pytest tests/features/test_go_back.py

"go back" (or "wrong", "undo", "I made a mistake") removes the last answer
and asks that question again. After the outcome it reopens the assessment;
the new outcome says whether the advice changed, and a correction never
quietly talks a family out of emergency care.
"""

from helpers import born

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.reading.commands import _wants_back
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CH, PHONE = "whatsapp", "923000006666"


def answer(conv, store, value_for):
    """Answer the pending question: value_for(sign) -> reply text."""
    st = store.get_conversation(CH, PHONE)
    return conv.handle(CH, PHONE, value_for(st["pending"]))


def test_go_back(check, tmp_path):

    for phrase in ["go back", "Go back!", "wrong", "oops", "I made a mistake", "undo", "change my answer"]:
        check(f"{phrase!r} means go back", _wants_back(phrase), True)
    for phrase in ["she went back to school", "no", "back pain", "yes"]:
        check(f"{phrase!r} does not", _wants_back(phrase), False)

    tmp = tmp_path / "go_back.db"
    store = SQLiteStore(tmp)
    e = Engine()
    conv = Conversation(e, store, require_enrolment=False)
    store.register_child(store.household_for("phone", PHONE), "Sana", dob=born(48))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she is unwell")
    conv.handle(CH, PHONE, "no")  # not swallowed anything harmful, not hurt
    aid = store.get_conversation(CH, PHONE)["assessment_id"]

    # Mid-assessment: the first danger-sign question, tapped wrong.
    first = store.get_conversation(CH, PHONE)["pending"]
    conv.handle(CH, PHONE, "no")  # "drinking normally? no" = danger sign
    check("the wrong answer was recorded", first in conv.store.facts(aid), True)
    out = conv.handle(CH, PHONE, "go back")
    check("go back removes it", first in conv.store.facts(aid), False)
    check("and asks that question again", store.get_conversation(CH, PHONE)["pending"], first)
    check("the question is repeated to the parent", any(x.kind == "question" for x in out), True)

    # Finish with a danger sign (emergency), then correct it after the outcome.
    def healthy(s):
        if e.signs[s]["type"] == "number":
            return "30"
        return "yes" if e.signs[s].get("polarity", "yes") == "no" else "no"

    conv.handle(CH, PHONE, "yes")  # drinking normally
    conv.handle(CH, PHONE, "yes")  # vomits everything: danger sign
    for _ in range(30):
        if store.get_conversation(CH, PHONE)["stage"] != "asking":
            break
        answer(conv, store, healthy)
    check("an emergency outcome first", store.outcome_before(aid), "pink")

    out = conv.handle(CH, PHONE, "wrong")
    check("after the outcome, go back reopens the last answer", store.get_conversation(CH, PHONE)["stage"], "asking")
    # Keep undoing until the vomiting answer is the one being asked again.
    for _ in range(30):
        if store.get_conversation(CH, PHONE)["pending"] == "vomits_everything":
            break
        conv.handle(CH, PHONE, "go back")
    conv.handle(CH, PHONE, "no")
    for _ in range(30):
        stage = store.get_conversation(CH, PHONE)["stage"]
        if stage in ("immunisation", "profile"):
            # the vaccine questions, just before a home-care or seen-today result
            conv.handle(CH, PHONE, "yes" if stage == "immunisation" else "no")
            continue
        if stage != "asking":
            break
        answer(conv, store, healthy)
    texts = " ".join(m["text"] for m in store.messages(aid)[-12:]).lower()
    check("the changed outcome is flagged as updated", "updated recommendation" in texts, True)
    check("and lowering an emergency still says go if worried", "emergency anyway" in texts, True)
    check(
        "the record has one set of findings, not two",
        store.db.execute("SELECT COUNT(*) FROM finding WHERE assessment_id=? AND colour='pink'", (aid,)).fetchone()[0],
        0,
    )
    audited = [r_["action"] for r_ in store.db.execute("SELECT action FROM audit").fetchall()]
    check("the undo and the change are audited", "answer_undone" in audited and "outcome_changed" in audited, True)

    from shalamar_paediatrics.staff import cases as staff_cases

    step = next(x for x in staff_cases.case(e, store, aid)["answered"] if x["question"] == "vomits_everything")
    check("the admin view shows what it was before", step["changed_from"], "Yes")
