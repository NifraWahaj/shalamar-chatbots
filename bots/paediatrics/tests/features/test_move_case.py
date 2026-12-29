"""A finished check can be put on the right child when the wrong one was picked.

    uv run pytest tests/features/test_move_case.py

A family with more than one child picks which child the check is about at the start, and
picking the wrong one is easy. Nothing could undo it: the check stayed on the wrong child's
record, and the only remedy was to delete it and ask the parent to answer twenty questions
again.

It is moved rather than rewritten quietly: the old child goes into the Audit Log and the case
shows where it came from, who moved it and when, the way a paper chart is corrected.
"""

import pytest
from helpers import Chat, e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.staff import movecase, registration
from shalamar_paediatrics.store import SQLiteStore

MOTHER = "923000009601"
STAFF = {"name": "Dr Test", "username": "drtest"}
OTHER = {"name": "Dr Other", "username": "drother"}


def family(tmp_path, name="move.db"):
    """One family, two children, and a finished check on the first of them."""
    store = SQLiteStore(tmp_path / name)
    registration.register(
        store,
        STAFF,
        MOTHER,
        "",
        [{"name": "Hina", "dob": "2023-01-01"}, {"name": "Sara", "dob": "2024-06-01"}],
    )
    store.grant_access(MOTHER)
    store.set_consent(MOTHER, "paediatrics", "agreed")
    store.set_study(MOTHER, "paediatrics", True)
    home = store.household_for("phone", MOTHER)
    for kid in store.children(home):
        store.accept_child_code(kid.id)
    kids = store.children(home)
    assessment = store.start_assessment(kids[0].id)
    return store, kids, assessment.id


def test_a_check_moves_to_the_other_child(check, tmp_path):
    store, kids, aid = family(tmp_path)
    hina, sara = kids[0], kids[1]

    before = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (aid,)).fetchone()
    check("it starts on the first child", before["child_id"], hina.id)

    out = movecase.move(store, STAFF, aid, sara.id)

    after = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (aid,)).fetchone()
    check("and is now on the other one", after["child_id"], sara.id)
    check("one move is recorded", len(out["moves"]), 1)
    check("naming where it came from", out["moves"][0]["was"], "Hina")
    check("and where it went", out["moves"][0]["now"], "Sara")
    check("and who moved it", out["moves"][0]["by"], "drtest")

    entries = [a for a in store.audit_between(None, None) if a["action"] == "case_moved"]
    check("the Audit Log has it", len(entries), 1)
    check("with both children in it", hina.id in entries[0]["detail"] and sara.id in entries[0]["detail"], True)
    check("the chain still verifies", store.verify_audit()["ok"], True)


def test_the_case_page_shows_the_move(check, tmp_path):
    store, kids, aid = family(tmp_path, "shown.db")
    seen = {"moves": movecase.moves(store, aid), "siblings": movecase.siblings(store, aid)}
    check("nothing to show before", seen["moves"], [])
    check("and the other child is offered", [s["name"] for s in seen["siblings"]], ["Sara"])

    movecase.move(store, STAFF, aid, kids[1].id)
    seen = {"moves": movecase.moves(store, aid), "siblings": movecase.siblings(store, aid)}
    check("the move is on the case", len(seen["moves"]), 1)
    check("it says where from", seen["moves"][0]["was"], "Hina")
    check("and the child it is now on is no longer offered", [s["name"] for s in seen["siblings"]], ["Hina"])


def test_it_will_not_cross_families(check, tmp_path):
    """The rule that matters: one family's clinical record must never land in another's."""
    store, kids, aid = family(tmp_path, "cross.db")
    registration.register(store, STAFF, "923000009602", "", [{"name": "Bilal", "dob": "2023-05-05"}])
    elsewhere = store.children(store.household_for("phone", "923000009602"))[0]

    with pytest.raises(movecase.Refused) as refused:
        movecase.move(store, STAFF, aid, elsewhere.id)
    check("it is refused", "same family" in str(refused.value), True)

    still = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (aid,)).fetchone()
    check("and nothing moved", still["child_id"], kids[0].id)
    check(
        "nothing was written to the Audit Log",
        [a for a in store.audit_between(None, None) if a["action"] == "case_moved"],
        [],
    )


def test_the_mistakes_it_refuses(check, tmp_path):
    store, kids, aid = family(tmp_path, "refuse.db")

    with pytest.raises(movecase.Refused) as same:
        movecase.move(store, STAFF, aid, kids[0].id)
    check("onto the child it is already on", "already on that child" in str(same.value), True)

    with pytest.raises(movecase.Refused) as gone:
        movecase.move(store, STAFF, "no-such-case", kids[1].id)
    check("a case that does not exist", "no longer exists" in str(gone.value), True)


def test_the_answers_travel_with_it(check, tmp_path):
    """Nothing is copied: the answers, the conversation and the result hang off the check."""
    store = SQLiteStore(tmp_path / "facts.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    registration.register(
        store,
        STAFF,
        MOTHER,
        "",
        [{"name": "Hina", "dob": "2023-01-01"}, {"name": "Sara", "dob": "2024-06-01"}],
    )
    store.grant_access(MOTHER)
    store.set_consent(MOTHER, "paediatrics", "agreed")
    store.set_study(MOTHER, "paediatrics", True)
    home = store.household_for("phone", MOTHER)
    for kid in store.children(home):
        store.accept_child_code(kid.id)
    kids = store.children(home)

    aid = store.start_assessment(kids[0].id).id
    store.record_fact(aid, "fever", True, "asked")
    store.record_fact(aid, "breaths_per_minute", 44.0, "asked")

    movecase.move(store, STAFF, aid, kids[1].id)

    check("the answers are still there", conv.store.facts(aid).get("fever"), True)
    check("every one of them", conv.store.facts(aid).get("breaths_per_minute"), 44.0)
    check(
        "and the check is the same check",
        store.db.execute("SELECT id FROM assessment WHERE id=?", (aid,)).fetchone()["id"],
        aid,
    )


def test_moving_it_back_is_recorded_too(check, tmp_path):
    """Two moves, both kept. A correction of a correction is still a correction."""
    store, kids, aid = family(tmp_path, "back.db")
    movecase.move(store, STAFF, aid, kids[1].id)
    out = movecase.move(store, OTHER, aid, kids[0].id)

    check("both are on the case", len(out["moves"]), 2)
    check("oldest first", [m["now"] for m in out["moves"]], ["Sara", "Hina"])
    check("each with who did it", [m["by"] for m in out["moves"]], ["drtest", "drother"])
    check("the chain still verifies", store.verify_audit()["ok"], True)
