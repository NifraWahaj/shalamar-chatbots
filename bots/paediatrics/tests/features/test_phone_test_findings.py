"""
Found on phone tests: a baby under 2 months is told the emergency at once, "1 month"
not "1 months", a wrong code while choosing a child says the code did not work, and the same
instruction is not said twice in a row.

    uv run pytest tests/features/test_phone_test_findings.py
"""

import tempfile
from datetime import date, timedelta
from pathlib import Path

from helpers import CH, Chat, e, paediatric_case
from helpers import handed_back as _handed_back

from shalamar import access as acc
from shalamar import staff_actions
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore


def family(*children):
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    home = store.household_for(CH, "923000005005")
    for name, days in children:
        store.register_child(home, name, dob=str(date.today() - timedelta(days=days)))
    return store, conv


def test_under_two_months_is_an_emergency_at_once(check):
    _store, conv = family(("Noor", 35))
    asked = conv.greeting(CH, "923000005005")
    check("one month, not one months", "Noor (1 month)" in asked[-1].text, True)
    out = conv.handle(CH, "923000005005", "yes")
    check("the emergency at once, no opening question", out[0].kind, "result")
    check("and it is the emergency", out[0].data["colour"], "pink")


def test_a_wrong_code_while_choosing_a_child(check):
    _store, conv = family(("Ali", 900), ("Sara", 400))
    conv.greeting(CH, "923000005005")
    out = conv.handle(CH, "923000005005", "123456")
    check("told the code did not work", out[0].text, acc.WRONG_CODE)
    check("and asked again who it is about", out[-1].kind, "choice")


def test_the_same_instruction_once(check):
    store, conv = family(("Ali", 900))
    conv.greeting(CH, "923000005005")
    conv.handle(CH, "923000005005", "yes")
    conv.handle(CH, "923000005005", "loose motions")
    answers = {"unable_to_drink": "yes", "diarrhoea": "yes", "stiff_neck": "yes"}
    said = []
    for _ in range(40):
        state = store.get_conversation(CH, "923000005005")
        pending = state.get("pending")
        if pending == "drinking_eagerly_thirsty":
            break
        out = conv.handle(CH, "923000005005", answers.get(pending, "no"))
        said += [r.text for r in out if r.kind == "instruction"]
    check(
        "asked about drinking eagerly",
        store.get_conversation(CH, "923000005005")["pending"],
        "drinking_eagerly_thirsty",
    )
    check("'Offer your child some water.' said once", said.count("Offer your child some water."), 1)


def test_a_code_with_words_around_it(check):
    from shalamar.codes import codes_in

    for text in ("my code is 3972 42", "mera code 397242 hai", "code: 397242", "کوڈ ۳۹۷۲۴۲"):
        check(f"read: {text}", codes_in(text), ["397242"])
    check("a sentence with a number is not a code", codes_in("she has fever 2 days"), [])


def test_language_typed_at_the_consent(check, tmp_path):
    from shalamar_paediatrics.staff import registration

    store = SQLiteStore(tmp_path / "c.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    staff = {"id": "", "username": "test", "name": "Test"}
    code = registration.register(store, staff, "923000005006", "", [{"name": "Zara", "dob": "2026-04-01"}])["codes"][0][
        "code"
    ]
    conv.handle(CH, "923000005006", code)
    conv.handle(CH, "923000005006", "english")
    out = conv.handle(CH, "923000005006", "urdu")
    labels = [o["label"] for o in out[-1].data["options"]]
    check("the consent is asked again, now in Urdu", labels, ["میں متفق ہوں", "میں متفق نہیں ہوں"])


def test_voice_notes_asked_after_a_no_then_a_yes(check, tmp_path):
    from shalamar_paediatrics.staff import registration

    store = SQLiteStore(tmp_path / "v.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    staff = {"id": "", "username": "test", "name": "Test"}
    phone = "923000005007"
    code = registration.register(store, staff, phone, "", [{"name": "Zara", "dob": "2026-04-01"}])["codes"][0]["code"]
    conv.handle(CH, phone, code)
    conv.handle(CH, phone, "Urdu")
    conv.handle(CH, phone, "nahi")  # does not agree
    conv.handle(CH, phone, "hi")  # changes their mind: asked again
    conv.handle(CH, phone, "theek hai")
    out = conv.handle(CH, phone, "haan")  # yes to the study
    check("after the agreement, the check goes on", store.get_conversation(CH, phone)["stage"], "identify")
    check("with the thanks first", len(out) >= 2, True)


def test_a_wrong_code_in_the_middle_of_a_check_is_not_an_answer(check, tmp_path):
    from shalamar_paediatrics.staff import registration

    store = SQLiteStore(tmp_path / "w.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    staff = {"id": "", "username": "test", "name": "Test"}
    phone = "923000005008"
    code = registration.register(store, staff, phone, "", [{"name": "Hamza", "dob": "2024-06-01"}])["codes"][0]["code"]
    for text in (code, "English", "I agree", "Yes", "yes", "asdf qwer", "zzz"):
        conv.handle(CH, phone, text)
    check("at the harm question", store.get_conversation(CH, phone)["stage"], "harm_check")
    for wrong in ("100001", "100002"):
        out = conv.handle(CH, phone, wrong)
        check(f"{wrong}: told the code did not work", out[0].text, acc.WRONG_CODE)
    check("and no emergency from it", any(r.kind == "result" for r in out), False)
    check("still at the harm question", store.get_conversation(CH, phone)["stage"], "harm_check")


def test_an_answer_after_the_doctor_finished_and_a_new_question(check):

    store, conv = family(("Ali", 900))
    phone = "923000005005"
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    conv.handle(CH, phone, "cough")
    aid = store.get_conversation(CH, phone)["assessment_id"]
    staff_actions.doctor_message(store, *paediatric_case(store, aid)[:2], "How is he?", by="Dr Test")
    staff_actions.doctor_end(
        store, *paediatric_case(store, aid)[:2], by="Dr Test", note=_handed_back(store, aid, "Dr Test")
    )
    # Something new is asked after the doctor finished (here: the drinking question again).
    asked = prompts.ask(conv.engine, "unable_to_drink", None)
    conv.turn(CH, phone).log(None, asked, "unable_to_drink")
    out = conv.handle(CH, phone, "yes")
    check("taken as the answer, not as a message for the doctor", "Back to the questions" in (out[0].text or ""), False)


def test_meta_per_number_limit_is_sent_again(check, monkeypatch):
    """Meta's "pair rate limit hit" (131056): the message is sent again after a wait, not lost."""
    import io
    import urllib.error

    from shalamar import whatsapp

    tries = []

    def fake_open(request, timeout):
        tries.append(1)
        if len(tries) < 3:
            body = io.BytesIO(b'{"error":{"code":131056,"message":"pair rate limit hit"}}')
            raise urllib.error.HTTPError("u", 400, "Bad Request", {}, body)
        return b"{}"

    monkeypatch.setattr(whatsapp, "LIVE", True)
    monkeypatch.setattr(whatsapp, "_open", fake_open)
    monkeypatch.setattr(whatsapp.time, "sleep", lambda s: None)
    check("sent in the end", whatsapp.send("923000005009", {"type": "text", "text": {"body": "hi"}}), True)
    check("after two waits", len(tries), 3)

    tries.clear()

    def other_error(request, timeout):
        tries.append(1)
        raise urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b'{"error":{"code":100}}'))

    monkeypatch.setattr(whatsapp, "_open", other_error)
    check(
        "another refusal is not sent again",
        whatsapp.send("923000005009", {"type": "text", "text": {"body": "hi"}}),
        False,
    )
    check("tried once", len(tries), 1)
