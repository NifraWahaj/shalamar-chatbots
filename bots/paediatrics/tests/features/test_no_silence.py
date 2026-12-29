"""No silence at any step (silence looks like a broken chatbot).

    uv run pytest tests/features/test_no_silence.py

A family is walked through every step: an unregistered number, a wrong code, consent (and
declining it), the language, which child, the opening question, the questions, the vaccine
question, the result, a check-in, a doctor writing mid-check and finishing, the chatbot stopped
for the family and paused for everyone. At each step, every message below is sent to a copy of
the conversation, and each must get at least one WhatsApp message back.

The one deliberate quiet: once a family has replied to a doctor (and been told it was sent),
their further messages in that chat go to the doctor alone, as in any chat with a person.
"""

import sqlite3

import pytest
from helpers import Chat, OnWhatsApp, as_messages, e, paediatric_case
from helpers import handed_back as _handed_back

from shalamar import staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
STAFF = {"name": "Dr. Test", "username": "drtest"}
ODD = [
    "",
    "hi",
    "ok",
    "thanks",
    "?",
    "asdfgh",
    "👍",
    "go back",
    "start again",
    "9",
    "haan",
    "nahi",
    "میں سمجھا نہیں",
    "I can't get there",
    "she is not breathing",
]


@pytest.fixture
def silences(tmp_path):
    """Plays the steps; returns every (step, message) that got nothing back."""
    db = tmp_path / "main.db"
    store = SQLiteStore(db)
    conv = Chat(Conversation(e, store, require_enrolment=True))
    found = []
    copies = iter(range(10_000))

    def probe(phone, step, *, held=False):
        for text in ODD:
            copy = tmp_path / f"copy{next(copies)}.db"
            src, dst = sqlite3.connect(db), sqlite3.connect(copy)
            src.backup(dst)
            src.close()
            dst.close()
            played = Conversation(e, SQLiteStore(copy), require_enrolment=True)
            if held:  # what a family is told then is the platform's
                heard = OnWhatsApp(played).handle(CH, phone, text)
            else:
                heard = as_messages(Chat(played).handle(CH, phone, text))
            if not heard:
                found.append((step, text))

    def answer(phone):
        state = store.get_conversation(CH, phone)
        if state["stage"] == "immunisation":
            return "yes"
        spec = e.signs[state["pending"]]
        if spec["type"] == "number":
            return "30" if state["pending"] == "breaths_per_minute" else "2"
        return "no" if spec.get("polarity", "yes") == "yes" else "yes"

    code = registration.register(store, STAFF, "03000004333", "MR-9", [{"name": "Khadija", "dob": "2025-04-01"}])
    p = "923000004333"
    probe("923009999999", "an unregistered number")
    probe(p, "registered, before the code")
    conv.handle(CH, p, "123456")
    probe(p, "after a wrong code")
    conv.handle(CH, p, code["codes"][0]["code"])
    probe(p, "language")
    conv.handle(CH, p, "English")
    probe(p, "consent")
    conv.handle(CH, p, "I agree")
    conv.handle(CH, p, "Yes")  # yes to the study
    probe(p, "which child")
    conv.handle(CH, p, "yes")
    probe(p, "the opening question")
    conv.handle(CH, p, "she has cough and fever")
    probed = set()
    for _ in range(80):
        state = store.get_conversation(CH, p)
        if not state or state["stage"] not in ("asking", "immunisation"):
            break
        step = state["pending"] or state["stage"]
        if step not in probed and (len(probed) % 5 == 0 or step in ("immunisation", "other_worry")):
            probe(p, f"the question {step}")
        probed.add(step)
        conv.handle(CH, p, answer(p))
    probe(p, "after the result")

    state = store.get_conversation(CH, p)
    questions = checkin_plan.plan(e, e.classify({"age_months": 30, "fever": True}))
    store.add_checkin(
        state["assessment_id"],
        CH,
        p,
        state["child_id"],
        "2000-01-01T00:00:00+00:00",
        questions[1] if questions else e.rules["checkins"]["default"]["questions"],
    )
    conv.start_checkin(store.due_checkins(CH, "2100-01-01T00:00:00")[0])
    probe(p, "a check-in")

    code2 = registration.register(store, STAFF, "03004340334", "MR-10", [{"name": "Ali", "dob": "2024-01-01"}])
    q = "923004340334"
    conv.handle(CH, q, code2["codes"][0]["code"])
    conv.handle(CH, q, "I don't agree")
    probe(q, "consent declined")
    for text in ("hi", "English", "I agree", "Yes", "yes", "he has fever"):
        conv.handle(CH, q, text)
    aid = store.get_conversation(CH, q)["assessment_id"]
    staff_actions.doctor_message(
        store, *paediatric_case(store, aid)[:2], "Hello, I am looking at Ali's answers.", "Dr. Test"
    )
    probe(q, "a doctor writing mid-check", held=True)
    staff_actions.doctor_end(
        store, *paediatric_case(store, aid)[:2], "Dr. Test", note=_handed_back(store, aid, "Dr. Test")
    )
    probe(q, "the doctor finished")
    staff_actions.stop(store, *paediatric_case(store, aid), None)
    probe(q, "stopped for this family", held=True)
    store.pause(by="admin", reason="test")
    probe(p, "paused for everyone", held=True)
    return found


def test_no_silence(check, silences):
    check("every message at every step gets a reply", silences, [])


def test_doctor_chat_confirmed_once(check, tmp_path):
    store = SQLiteStore(tmp_path / "d.db")
    conv = OnWhatsApp(Conversation(e, store, require_enrolment=False))
    p = "923000001234"
    store.register_child(store.household_for(CH, p), "Ali", dob="2024-01-01")
    conv.greeting(CH, p)
    conv.handle(CH, p, "yes")
    conv.handle(CH, p, "he has fever")
    aid = store.get_conversation(CH, p)["assessment_id"]
    staff_actions.doctor_message(store, *paediatric_case(store, aid)[:2], "How is he now?", "Dr. Test")
    first = conv.handle(CH, p, "better, thank you")
    check(
        "the first reply to the doctor: told it was sent", first[0].text, "Sent to Shalamar staff, who will reply here."
    )
    again = conv.handle(CH, p, "he ate a little")
    check("the next: to the doctor only", [r.text for r in again], [])
    staff_actions.doctor_message(store, *paediatric_case(store, aid)[:2], "Good. Keep giving fluids.", "Dr. Test")
    check("after the doctor writes again: told again", conv.handle(CH, p, "ok")[0].kind, "note")


def test_thanks_after_a_result(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    p = "923000001235"
    store.register_child(store.household_for(CH, p), "Sana", dob="2024-01-01")
    conv.greeting(CH, p)
    conv.handle(CH, p, "yes")
    conv.handle(CH, p, "she has a cough")
    for _ in range(80):
        state = store.get_conversation(CH, p)
        if state["stage"] not in ("asking", "immunisation"):
            break
        if state["stage"] == "immunisation":
            conv.handle(CH, p, "yes")
            continue
        spec = e.signs[state["pending"]]
        reply = "2" if spec["type"] == "number" else "no" if spec.get("polarity", "yes") == "yes" else "yes"
        if state["pending"] == "breaths_per_minute":
            reply = "30"
        conv.handle(CH, p, reply)
    out = conv.handle(CH, p, "thanks")
    check(
        "a closing line",
        out[0].text,
        "You're welcome. If you are worried about Sana again, send Hi to start a new check.",
    )
    check("and no new check started", store.get_conversation(CH, p)["stage"], "done")
