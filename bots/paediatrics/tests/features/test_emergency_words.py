"""Emergency words, and an injury in the first message (at any later step: test_injury_at_every_step.py).

    uv run pytest tests/features/test_emergency_words.py

Words that mean an emergency now ("not breathing", "behosh", "بے ہوش") are read in English, Roman
Urdu and Urdu, in any message, whole words only. An injury, burn, bite, poisoning or swallowed
object in the first message is an emergency at once, with no questions.
"""

import pytest
from helpers import e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"


@pytest.fixture
def conv(tmp_path):
    return Conversation(e, SQLiteStore(tmp_path / "w.db"), require_enrolment=False)


def emergency(replies) -> bool:
    return any(r.kind == "result" and r.data.get("emergency") for r in replies)


@pytest.mark.parametrize(
    "said",
    [
        "she is not breathing",
        "she isn't breathing",
        "she isn’t breathing",
        "he isnt breathing",
        "she cant breath",
        "my son can't breath!",
        "Baby CANNOT breath",
        "bacha saans nahi le raha",
        "woh behosh ho gaya hai",
        "jhatke lag rahe hain abhi",
        "honth neele ho gaye",
        "بچہ بے ہوش ہے",
        "سانس نہیں لے رہا",
        "ایمرجنسی",
        "he fainted",
        "she keeps fainting",
        "gasping for air",
        "he is gasping for breath",
    ],
)
def test_emergency_words_in_any_language(check, conv, said):
    check(f"{said!r}: an emergency", emergency(conv.handle(CH, "923000007001", said)), True)


@pytest.mark.parametrize(
    "said",
    [
        "is this an emergency?",
        "she is breathing fine",
        "hosh mein hai, theek hai",
        "saans theek hai",
        "no breathing problem",
        "she has a cough but no breathing difficulty",
        "she isn't breathless",
        "he holds his breath when he cries",
        "take a deep breath",
        "she looks faint and tired",
        "he gasped when he saw the cat",
    ],
)
def test_not_an_emergency(check, conv, said):
    check(f"{said!r}: not an emergency", emergency(conv.handle(CH, "923000007002", said)), False)


def test_emergency_words_mid_check(check, conv):
    phone = "923000007003"
    conv.store.register_child(conv.store.household_for(CH, phone), "Ali", dob="2023-01-01")
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    conv.handle(CH, phone, "he has fever")
    check("at a question: an emergency", emergency(conv.handle(CH, phone, "ab woh behosh hai")), True)


@pytest.mark.parametrize(
    "first",
    [
        "she has a broken arm",
        "he fell off the bed",
        "burned her hand on the stove",
        "a dog bit him",
        "he swallowed a coin",
        "he hit his head",
        "seerhiyon se gir gaya",
        "haath jal gaya",
        "kuch kha liya hai shayad zehar",
        "بچہ سیڑھیوں سے گر گیا",
        "ہاتھ جل گیا",
    ],
)
def test_injury_in_the_first_message(check, conv, first):
    phone = "923000007010"
    conv.store.register_child(conv.store.household_for(CH, phone), "Sana", dob="2023-01-01")
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    out = conv.handle(CH, phone, first)
    check(f"{first!r}: an emergency at once", emergency(out), True)
    check("no questions", any(r.kind in ("question", "choice") for r in out), False)
    check("the check is closed", conv.store.get_conversation(CH, phone), None)
    check("staff alerted", any(a["kind"] == "emergency" for a in conv.store.alerts()), True)


def test_injury_quoted_and_words_kept(check, conv):
    phone = "923000007011"
    conv.store.register_child(conv.store.household_for(CH, phone), "Sana", dob="2023-01-01")
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    aid = conv.store.get_conversation(CH, phone)["assessment_id"]
    out = conv.handle(CH, phone, "She fell off the bed. Now crying a lot")
    result = next(r.data for r in out if r.kind == "result")
    # In the agreed layout: the child's name, and the parent's words as the reason.
    check("families are not told why", result["why"], None)
    check("named, as every emergency is", result["header"], "Emergency: Sana needs a doctor now.")
    check("with the map pin", bool(result.get("location")), True)
    check("their words are kept for staff", conv.store.parent_words(aid), "She fell off the bed. Now crying a lot")


@pytest.mark.parametrize("first", ["such a cute baby but she has fever", "she has a cough", "his head is hot"])
def test_not_an_injury(check, conv, first):
    phone = "923000007012"
    conv.store.register_child(conv.store.household_for(CH, phone), "Sana", dob="2023-01-01")
    conv.greeting(CH, phone)
    conv.handle(CH, phone, "yes")
    check(f"{first!r}: the questions start", emergency(conv.handle(CH, phone, first)), False)
