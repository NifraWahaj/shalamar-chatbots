"""Children Shalamar has on record are offered, not asked for.

uv run pytest tests/features/test_registered.py
"""

from helpers import Chat

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

CH, PHONE = "whatsapp", "923000004333"


def test_registered(check, tmp_path):

    tmp = tmp_path / "registered.db"
    store = SQLiteStore(tmp)
    conv = Conversation(Engine(), store, require_enrolment=False)
    home = store.household_for("phone", PHONE)
    ayesha = store.register_child(home, "Ayesha", dob="2024-06-10", emr_id="MR-1")

    again = store.register_child(home, "Ayesha", dob="2024-06-10", emr_id="MR-1")
    check("registering again does not duplicate", len(store.children(home)), 1)
    check("same child", again.id, ayesha.id)
    check("marked as on record", ayesha.source, "registered")

    out = conv.greeting(CH, PHONE)
    check(
        "one child on record: asked to confirm, not for a name",
        out[-1].text.startswith("Is this about Ayesha"),
        True,
    )
    first = conv.handle(CH, PHONE, "ya")
    check(
        "no profile offer: straight into the check",
        (first[-1].text, first[-1].data.get("options")),
        ("What has brought you here about Ayesha today?", None),
    )
    state = store.get_conversation(CH, PHONE)
    check("yes picks her", state["child_id"], ayesha.id)
    aid = state["assessment_id"]
    src = store.sources(aid)
    check("age comes from the record, not asked", src.get("age_months"), "carried")

    conv.handle(CH, PHONE, "start again")
    store.register_child(home, "Ali", dob="2022-01-01")
    out = conv.handle(CH, PHONE, "hi")
    labels = [o["label"] for o in out[-1].data.get("options", [])]
    check("two on record: both offered", labels == ["Ayesha (2 years)", "Ali (4 years)"], True)

    out = conv.handle(CH, PHONE, "Someone else")
    check("someone else: told only registered children can be checked", "has registered" in out[-1].text, True)
    conv.handle(CH, PHONE, "Zara")
    check("and no child is added by the chat", sorted(k.label for k in store.children(home)), ["Ali", "Ayesha"])

    # Starting twice (page load, then a family picked) must not carry the
    # first greeting into the assessment.
    phone2 = "923000009999"
    store.register_child(store.household_for("phone", phone2), "Sana", dob="2024-01-01")
    conv.greeting(CH, phone2)
    conv.greeting(CH, phone2)
    conv.handle(CH, phone2, "yes")
    aid = store.get_conversation(CH, phone2)["assessment_id"]
    greetings = [m for m in store.messages(aid) if m["text"].startswith("I work out how urgently")]
    check("one greeting in the chat, not two", len(greetings), 1)

    # "maybe" is doubt: on a physical check the parent is coached once more,
    # then it is recorded as not sure - never as a yes.
    conv.handle(CH, phone2, "she has cough and is breathing fast")
    for _ in range(12):
        st = store.get_conversation(CH, phone2)
        if st["pending"] == "chest_indrawing":
            break
        spec = conv.engine.signs[st["pending"]]
        conv.handle(
            CH,
            phone2,
            "30"
            if spec["type"] == "number"
            else (
                "yes"
                if st["pending"] == "cough_or_difficult_breathing"
                else ("no" if spec.get("polarity", "yes") == "yes" else "yes")
            ),
        )
    out = conv.handle(CH, phone2, "maybe")
    check("'maybe' on a physical check gets the instruction again", out[0].kind, "instruction")
    conv.handle(CH, phone2, "maybe")
    check("then it is recorded as not sure, not yes", conv.store.facts(aid).get("chest_indrawing", "missing"), None)


def test_a_late_no_to_is_this_about(check, tmp_path):
    """ "Yes" to "Is this about Khadija?", then a "No" (a quoted reply to that question)
    after the opening question. The chatbot asks again, and "No" is told only registered children
    can be checked, instead of "I can only help with Khadija's health"."""
    store = SQLiteStore(tmp_path / "late_no.db")
    conv = Chat(Conversation(Engine(), store, require_enrolment=True))
    staff = {"name": "Dr. Test", "username": "drtest"}
    out = registration.register(store, staff, "03000004333", "MR-9", [{"name": "Khadija", "dob": "2025-04-01"}])
    code = out["codes"][0]["code"]
    conv.handle(CH, PHONE, code)
    conv.handle(CH, PHONE, "English")
    conv.handle(CH, PHONE, "I agree")
    out = conv.handle(CH, PHONE, "Yes")  # yes to the study
    check("asked whether it is about her", out[-1].text.startswith("Is this about Khadija"), True)
    conv.handle(CH, PHONE, "yes")

    out = conv.handle(CH, PHONE, "No")
    check("a bare No asks again whether it is about her", out[-1].text.startswith("Is this about Khadija"), True)
    check("with Yes and No", [o["label"] for o in out[-1].data["options"]], ["Yes", "No"])
    out = conv.handle(CH, PHONE, "No")
    check("No: only registered children", out[-1].text.startswith("This chatbot can only check children"), True)
    check("and the check is closed", store.get_conversation(CH, PHONE), None)

    conv.handle(CH, PHONE, "hi")
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "no")
    out = conv.handle(CH, PHONE, "yes")
    check("Yes: the opening question again", out[-1].text, "What has brought you here about Khadija today?")
    conv.handle(CH, PHONE, "she has fever")
    state = store.get_conversation(CH, PHONE)
    check(
        "and the check goes on",
        (state["stage"], store.parent_words(state["assessment_id"])),
        ("asking", "she has fever"),
    )
