"""One number per family, alerts for staff, a doctor talking to a family, and
first messages that are not about the child.

    uv run pytest tests/features/test_family_numbers.py
"""

from helpers import Chat, OnWhatsApp, paediatric_case
from helpers import handed_back as _handed_back

from shalamar import staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
STAFF = {"name": "Dr. Test", "username": "drtest"}


def to_result(conv, phone, yes=()):
    """Answer every question (signs in `yes` present, everything else healthy) to the end."""
    for _ in range(80):
        st = conv.store.get_conversation(CH, phone)
        if st and st["stage"] in ("immunisation", "profile"):
            # the vaccine questions, just before a home-care or seen-today result
            conv.handle(CH, phone, "yes" if st["stage"] == "immunisation" else "no")
            continue
        if not st or st["stage"] != "asking":
            return st
        spec = conv.engine.signs[st["pending"]]
        if spec["type"] == "number":
            ans = "30" if st["pending"] == "breaths_per_minute" else "2"
        else:
            present = st["pending"] in yes
            ans = "yes" if present == (spec.get("polarity", "yes") == "yes") else "no"
        conv.handle(CH, phone, ans)
    return conv.store.get_conversation(CH, phone)


def test_family_numbers(check, tmp_path):

    tmp = tmp_path / "fn.db"
    store = SQLiteStore(tmp)
    conv = Chat(Conversation(Engine(), store, require_enrolment=True))

    # 1. One number per family: a second number at registration is refused
    three = [
        {"phone": "03001110001", "relation": "Mother"},
        {"phone": "03001110002", "relation": "Father"},
    ]
    refused = registration.register(store, STAFF, "", "MR-1", [{"name": "Sana", "dob": "2023-05-01"}], numbers=three)
    check(
        "a second number is refused", refused.get("error"), "A family has one number: the parent who uses the chatbot."
    )
    out = registration.register(store, STAFF, "", "MR-1", [{"name": "Sana", "dob": "2023-05-01"}], numbers=three[:1])
    check("one number registered, with its code", len(out.get("codes", [])), 1)
    check("there is no adding a number later", hasattr(registration, "add_number"), False)
    m = "923001110001"
    check(
        "the same number twice is refused",
        "error"
        in registration.register(
            store,
            STAFF,
            "",
            "MR-2",
            [{"name": "X", "dob": "2023-01-01"}],
            numbers=[{"phone": "03009990001"}, {"phone": "03009990001"}],
        ),
        True,
    )
    check(
        "a number already in a family is refused",
        "error" in registration.register(store, STAFF, "03001110001", "MR-3", [{"name": "X", "dob": "2023-01-01"}]),
        True,
    )
    # MR numbers belong to children, and are optional until the EMR is linked
    ok = registration.register(store, STAFF, "03006660001", "", [{"name": "Rida", "dob": "2023-03-01", "mr": "MR-777"}])
    check("no family MR is needed", ok.get("ok"), True)
    check(
        "no child MR is needed either",
        registration.register(store, STAFF, "03006660009", "", [{"name": "Hadi", "dob": "2023-03-01"}]).get("ok"),
        True,
    )
    dup = registration.register(
        store, STAFF, "03006660002", "", [{"name": "Rida", "dob": "2023-03-01", "mr": "mr-777"}]
    )
    check(
        "a child MR already on record is refused, pointing to that family",
        "already registered" in dup.get("error", "") and "...0001" in dup.get("error", ""),
        True,
    )
    check(
        "the same MR for two children is refused",
        "error"
        in registration.register(
            store,
            STAFF,
            "03006660003",
            "",
            [{"name": "A", "dob": "2023-01-01", "mr": "MR-8"}, {"name": "B", "dob": "2023-01-01", "mr": "MR-8"}],
        ),
        True,
    )
    check(
        "adding a child whose MR is in another family is refused",
        "error"
        in registration.add_child(store, STAFF, "923006660009", {"name": "Rida", "dob": "2023-03-01", "mr": "MR-777"}),
        True,
    )
    # Without an MR: the same date of birth and a similar name is a possible duplicate
    registration.register(
        store,
        STAFF,
        "03005550001",
        "",
        [{"name": "Ayesha", "dob": "2024-03-02"}],
        numbers=[{"phone": "03005550001", "relation": "Mother"}],
    )
    d = registration.register(
        store,
        STAFF,
        "03005550002",
        "",
        [{"name": "Aisha", "dob": "2024-03-02"}],
        numbers=[{"phone": "03005550002", "relation": "Father"}],
    )
    check("same birthday, similar name: staff are asked first", d.get("needs_confirm"), True)
    check("the message names the family it may belong to", "...0001 (Mother)" in d.get("error", ""), True)
    check("nothing is registered until staff decide", store.enrolment("923005550002"), None)
    d2 = registration.register(
        store,
        STAFF,
        "03005550002",
        "",
        [{"name": "Aisha", "dob": "2024-03-02"}],
        numbers=[{"phone": "03005550002", "relation": "Father"}],
        confirm_duplicate=True,
    )
    check("'register anyway' goes ahead", d2.get("ok"), True)
    check(
        "and is in the audit log",
        store.db.execute("SELECT COUNT(*) FROM audit WHERE action='duplicate_overridden'").fetchone()[0],
        1,
    )
    check(
        "a different name on the same birthday is not flagged",
        registration.register(store, STAFF, "03005550003", "", [{"name": "Hamza", "dob": "2024-03-02"}]).get("ok"),
        True,
    )
    check(
        "the same name on a different birthday is not flagged",
        registration.register(store, STAFF, "03005550004", "", [{"name": "Ayesha", "dob": "2022-07-09"}]).get("ok"),
        True,
    )
    check(
        "adding a likely duplicate child to another family asks first",
        registration.add_child(store, STAFF, "923005550003", {"name": "Aysha", "dob": "2024-03-02"}).get(
            "needs_confirm"
        ),
        True,
    )
    fam = registration.family(store, m)
    check("the registry shows the family with its one number", [n["relation"] for n in fam["numbers"]], ["Mother"])
    conv.handle(CH, m, out["codes"][0]["code"])
    conv.handle(CH, m, "English")
    conv.handle(CH, m, "I agree")  # the language question, once after consent
    conv.handle(CH, m, "Yes")  # yes to the study

    # 2. An emergency raises an alert, once
    conv.handle(CH, m, "yes")
    conv.handle(CH, m, "she is very unwell")
    conv.handle(CH, m, "no")  # not swallowed anything harmful, not hurt
    to_result(conv, m, yes={"vomits_everything"})
    check("emergency result: alert", sum(a["kind"] == "emergency" for a in store.alerts()), 1)
    check("alerts start unseen", store.unseen_alerts(), 1)
    store.mark_alerts_seen("Dr. Test")
    check("mark all seen", store.unseen_alerts(), 0)

    # 3. A doctor talks to the family, through the whole platform; the chatbot keeps running
    alone, conv = conv, OnWhatsApp(conv.conv)
    aid = store.get_conversation(CH, m)["assessment_id"]
    res = staff_actions.doctor_message(
        store, *paediatric_case(store, aid)[:2], "How is her breathing now?", by="Dr. Test"
    )
    check("the doctor's message is sent", res.get("ok"), True)
    check(
        "it goes out as Shalamar Hospital, never the staff member's name",
        store.take_outbox(CH, m)[-1]["text"],
        "Shalamar Hospital: How is her breathing now?",
    )
    out2 = conv.handle(CH, m, "much better, she is sleeping")
    check(
        "a reply to the doctor is not answered by the chatbot, only said to be sent",
        [x.text for x in out2],
        ["Sent to Shalamar staff, who will reply here."],
    )
    last_in = [x for x in store.messages(aid) if x["direction"] == "in"][-1]
    check("it is marked as a reply to the doctor", last_in["data"].get("to_doctor"), "Dr. Test")
    check("the doctor gets an alert", any(a["kind"] == "doctor_reply" for a in store.alerts()), True)
    check("an emergency is still answered", conv.handle(CH, m, "she is not breathing")[0].data.get("emergency"), True)
    staff_actions.doctor_end(store, *paediatric_case(store, aid)[:2], by="Dr. Test")

    # Mid-check, the parent's "yes" to the doctor must not answer the chatbot.
    conv.handle(CH, m, "hi")
    conv.handle(CH, m, "yes")
    conv.handle(CH, m, "she has fever")
    aid2 = store.get_conversation(CH, m)["assessment_id"]
    asked = store.get_conversation(CH, m)["pending"]
    shown = store.last_question(CH, m)["text"]
    staff_actions.doctor_message(store, *paediatric_case(store, aid2)[:2], "Is she feeding today?", by="Dr. Test")
    out = conv.handle(CH, m, "yes")
    check(
        "a yes to the doctor goes to the doctor (said to be sent)",
        [x.text for x in out],
        ["Sent to Shalamar staff, who will reply here."],
    )
    check("and does not answer the chatbot's question", store.get_conversation(CH, m)["pending"], asked)
    check(
        "nor a no",
        ([x.kind for x in conv.handle(CH, m, "no")], store.get_conversation(CH, m)["pending"]),
        ([], asked),
    )
    check(
        "nor a tapped option number",
        store.get_conversation(CH, m)["pending"] == asked and [x.kind for x in conv.handle(CH, m, "1")] == [],
        True,
    )
    store.take_outbox(CH, m)
    staff_actions.doctor_end(
        store, *paediatric_case(store, aid2)[:2], by="Dr. Test", note=_handed_back(store, aid2, "Dr. Test")
    )
    check("ending the chat closes it", store.doctor_active(CH, m), None)
    check(
        "a family mid-check is told the doctor has finished, and how to carry on",
        [o["text"] for o in store.take_outbox(CH, m)],
        [conv.engine.rules["doctor_chat"]["ended"].format(by="Dr. Test")],
    )
    out = conv.handle(CH, m, "yes")
    check(
        "the next message is not taken as an answer: the question is asked again",
        ([x.kind for x in out], out[0].text, store.get_conversation(CH, m)["pending"]),
        (["note", "question"], conv.engine.rules["doctor_chat"]["back"], asked),
    )
    check("the same question as before, word for word", out[1].text, shown)
    well = "no" if conv.engine.signs[asked].get("polarity", "yes") == "yes" else "yes"
    conv.handle(CH, m, well)
    check("after that, answers go to the chatbot again", store.get_conversation(CH, m)["pending"] != asked, True)

    # A chat the doctor never ended runs out after 15 minutes: same as ending it.
    asked = store.get_conversation(CH, m)["pending"]
    staff_actions.doctor_message(store, *paediatric_case(store, aid2)[:2], "Thanks.", by="Dr. Test")
    store.db.execute("UPDATE doctor_chat SET until='2000-01-01T00:00:00+00:00'")
    store.db.commit()
    out = conv.handle(CH, m, "ok thanks doctor")
    check(
        "a timed-out chat: the next message brings the question back, not an answer",
        ([x.kind for x in out], store.get_conversation(CH, m)["pending"]),
        (["note", "question"], asked),
    )
    check("ending the chat hands everything back", (store.doctor_active(CH, m), store.doctor_chat(CH, m)), (None, None))
    check(
        "an empty message is refused",
        "error" in staff_actions.doctor_message(store, *paediatric_case(store, aid)[:2], "  ", by="Dr. Test"),
        True,
    )
    conv = alone

    # 4. A first message that is not about the child is brought back to the point, once
    conv.handle(CH, m, "restart")
    conv.handle(CH, m, "yes")
    out3 = conv.handle(CH, m, "its raining")
    check("off-topic: asked again", "What is worrying you about Sana" in out3[0].text, True)
    check("off-topic: no questions yet", store.get_conversation(CH, m)["stage"], "opening")
    conv.handle(CH, m, "its raining again")
    # It goes ahead: as the words name no symptom, the harm check comes first.
    check("a second message goes ahead", store.get_conversation(CH, m)["stage"], "harm_check")
    conv.handle(CH, m, "restart")
    conv.handle(CH, m, "yes")
    conv.handle(CH, m, "she is not herself today")
    check("'not herself' is about her health: no re-ask", store.get_conversation(CH, m)["stage"], "harm_check")
