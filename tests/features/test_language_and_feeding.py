"""
The language question and the drinking danger sign.

    uv run pytest tests/features/test_language_and_feeding.py

A family is asked once, right after agreeing to the pilot, which language they prefer. English
goes on; Urdu is kept, and the questions are asked in Urdu (tests/features/test_urdu.py). The drinking danger sign is one question, as in IMNCI:
"no" is an emergency.
"""

from helpers import e

from shalamar import registration
from shalamar.conversation import Conversation
from shalamar.store import SQLiteStore

STAFF = {"name": "Nurse Test", "username": "nurse"}
PHONE = "923000006001"
CH = "whatsapp"


def words(replies):
    return " ".join(r.text or "" for r in replies)


def registered(tmp_path, name="lang.db"):
    store = SQLiteStore(tmp_path / name)
    conv = Conversation(e, store, require_enrolment=True)
    out = registration.register(store, STAFF, PHONE, "", [{"name": "Zara", "dob": "2024-01-01"}])
    return store, conv, out["codes"][0]["code"]


def test_language_asked_first_then_consent(check, tmp_path):
    store, conv, code = registered(tmp_path)
    accepted = conv.handle(CH, PHONE, code)
    check("no 'code accepted': straight to the language", "Code accepted" in words(accepted), False)
    check(
        "first: which language",
        [o["label"] for o in accepted[-1].data["options"]],
        ["English", "Urdu – اردو"],
    )
    urdu = conv.handle(CH, PHONE, "Urdu – اردو")
    check("Urdu: no 'still being developed' note", "being developed" in words(urdu), False)
    check("the choice is kept", store.family_language(PHONE), "ur")
    check("then the consent, in Urdu", urdu[-1].data["options"][0]["label"], "میں متفق ہوں")
    after = conv.handle(CH, PHONE, "میں متفق ہوں")
    check("then the read-aloud question, in Urdu", after[-1].data["options"][0]["label"], "ہاں")
    store.clear_conversation(CH, PHONE)
    check("never asked again", "Which language" in words(conv.handle(CH, PHONE, "hi")), False)


def test_english_goes_straight_on(check, tmp_path):
    store, conv, code = registered(tmp_path, "en.db")
    conv.handle(CH, PHONE, code)
    conv.handle(CH, PHONE, "English")
    out = conv.handle(CH, PHONE, "I agree")
    check("no 'being developed' note", "being developed" in words(out), False)
    check("kept", store.family_language(PHONE), "en")
    check("then: read out loud?", "read out loud" in words(out), True)


def test_drinking_is_one_question(check, tmp_path):
    store, conv, code = registered(tmp_path, "feed.db")
    conv.handle(CH, PHONE, code)
    conv.handle(CH, PHONE, "English")
    conv.handle(CH, PHONE, "I agree")
    conv.handle(CH, PHONE, "No, text only")  # the read-aloud question, right after the language
    conv.handle(CH, PHONE, "Yes")  # is this about Zara?
    conv.handle(CH, PHONE, "cough since yesterday")
    check("the drinking question comes first", store.get_conversation(CH, PHONE)["pending"], "unable_to_drink")
    check("with the last 6 hours in it", e.signs["unable_to_drink"]["question"].startswith("In the last 6 hours"), True)
    conv.handle(CH, PHONE, "yes")
    check("yes: on to the next danger sign", store.get_conversation(CH, PHONE)["pending"], "vomits_everything")


def test_cannot_drink_is_emergency(check, tmp_path):
    _, conv, code = registered(tmp_path, "feed2.db")
    conv.handle(CH, PHONE, code)
    conv.handle(CH, PHONE, "English")
    conv.handle(CH, PHONE, "I agree")
    conv.handle(CH, PHONE, "No, text only")  # the read-aloud question, right after the language
    conv.handle(CH, PHONE, "Yes")  # is this about Zara?
    conv.handle(CH, PHONE, "cough since yesterday")
    out = conv.handle(CH, PHONE, "no")
    check(
        "cannot drink at all: emergency", any(r.kind == "result" and r.data.get("colour") == "pink" for r in out), True
    )
