"""
Only Shalamar adds children.

    uv run pytest tests/features/test_staff_adds_children.py

Families cannot add a child on WhatsApp, and only registered children are offered. "No" (or
typing "someone else") tells them to bring the child in or call to have them added; nothing is
added and staff are not asked to approve anything. Children are added only on the staff portal.
"""

from helpers import Chat, e

from shalamar import access as acc
from shalamar import registering
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

MOTHER = "923000008001"
STAFF = {"name": "Nurse Test", "username": "nurse"}


def signed_in(store, phone, children):
    registration.register(store, STAFF, phone, "", children)
    store.grant_access(phone)
    store.set_consent(phone, "paediatrics", "agreed")
    store.set_study(phone, "paediatrics", True)
    home = store.household_for("phone", phone)
    for kid in store.children(home):
        store.accept_child_code(
            kid.id
        )  # each child's own code sent (bots/paediatrics/src/shalamar_paediatrics/child_codes.py)
    return home


def words(replies):
    return " ".join(r.text for r in replies)


def test_staff_adds_children(check, tmp_path):
    store = SQLiteStore(tmp_path / "kids.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    home = signed_in(store, MOTHER, [{"name": "Ali", "dob": "2023-01-01"}])

    first = conv.handle("whatsapp", MOTHER, "hi")
    check(
        "one child: asked to confirm, with no 'Someone else' option",
        [o["label"] for o in first[-1].data["options"]],
        ["Yes", "No"],
    )
    out = conv.handle("whatsapp", MOTHER, "No")
    check(
        "no: told to come in or call to have them added",
        "only check children Shalamar has registered" in words(out) and "to have them added" in words(out),
        True,
    )
    check("nothing is added", [k.label for k in store.children(home)], ["Ali"])
    check("no request for staff", [a for a in store.alerts() if a["kind"] == "child_request"], [])
    conv.handle("whatsapp", MOTHER, "hi")
    out = conv.handle("whatsapp", MOTHER, "Add a new child")
    check("typing 'add a new child' gets the same", "to have them added" in words(out), True)

    # A registered number with no child on its list is told the same.
    empty = "923000008009"
    store.enrol(empty, "", "", acc.otp_expiry(), programmes={"paediatrics"})
    store.grant_access(empty)
    store.set_consent(empty, "paediatrics", "agreed")
    store.set_study(empty, "paediatrics", True)
    check(
        "no child on the list: told to call", "to have them added" in words(conv.handle("whatsapp", empty, "hi")), True
    )

    # Staff add a child on the portal: the family sees them once they send that child's code.
    added = registration.add_child(store, STAFF, MOTHER, {"name": "Sana", "dob": "2024-05-01"})
    check("staff add a child", added.get("ok"), True)
    check(
        "not offered before the child's code is sent",
        [o["label"] for o in conv.handle("whatsapp", MOTHER, "hi")[-1].data["options"]],
        ["Yes", "No"],
    )
    check(
        "the child's code goes straight to that child",
        "Sana" in words(conv.handle("whatsapp", MOTHER, added["code"])),
        True,
    )
    store.clear_conversation("whatsapp", MOTHER)  # that check left aside: the next one
    listed = conv.handle("whatsapp", MOTHER, "hi")[-1]
    check(
        "the family's list has the new child",
        [o["label"].split(" ")[0] for o in listed.data["options"]],
        ["Ali", "Sana"],
    )


def test_the_consent_page_is_in_every_language():
    """The sheet and the question after it: staff read them out in the family's own language."""
    form = registering._form("paediatrics")
    every = [("en", False), ("ur", True), ("pa", True)]
    assert [(said["language"], said["right_to_left"]) for said in form["sheet"]] == every
    assert [(said["language"], said["right_to_left"]) for said in form["ask_first"]] == every
    assert len({said["text"] for said in form["ask_first"]}) == 3
