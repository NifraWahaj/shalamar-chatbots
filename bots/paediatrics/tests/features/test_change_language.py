"""
A family can change their language, and restart in Urdu.

    uv run pytest tests/features/test_change_language.py

The language was asked once, right after consent, and then there was no way back: no word
changed it, and no staff screen showed it, so a number set to Urdu stayed on Urdu for the whole
pilot and the only remedy was to remove the family and register them again. The voice notes
have had "voice off" / "voice on" since the day they went in; this is the same idea.

The same message found the restart words: English and Roman Urdu only, no Urdu script, while
going back one answer already took واپس. A family stuck in Urdu, writing Urdu, could not start
the check again either, so the two faults compounded.
"""

from helpers import Chat, born, e

from shalamar.typed import _wants_language
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.reading.commands import _wants_restart
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

MOTHER = "923000009101"
STAFF = {"name": "Nurse Test", "username": "nurse"}


def signed_in(store, phone):
    registration.register(store, STAFF, phone, "", [{"name": "Ali", "dob": born(48)}])
    store.grant_access(phone)
    store.set_consent(phone, "paediatrics", "agreed")
    store.set_study(phone, "paediatrics", True)
    home = store.household_for("phone", phone)
    for kid in store.children(home):
        store.accept_child_code(kid.id)
    return home


def words(replies):
    return " ".join(r.text for r in replies)


def test_a_family_can_change_their_language(check, tmp_path):
    store = SQLiteStore(tmp_path / "lang.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    signed_in(store, MOTHER)

    asked = conv.signup._ask_language(MOTHER, "paediatrics")
    check("the language question says how to change it later", "type urdu, punjabi or english" in asked.text, True)

    conv.handle("whatsapp", MOTHER, "urdu")
    check("chosen", store.family_language(MOTHER), "ur")

    # Mid-check, with a question on screen: the way out has to work from here, not only
    # before anything has started.
    back = conv.handle("whatsapp", MOTHER, "english")
    check("switched back", store.family_language(MOTHER), "en")
    check("and said so, in the language just chosen", "English" in words(back), True)

    check(
        "the switch is on the record",
        [a["action"] for a in store.audit_between(None, None) if a["action"] == "language_switched"],
        ["language_switched"],
    )


def test_the_words_are_the_whole_message_only(check):
    check("on its own", _wants_language("urdu"), "ur")
    check("in Urdu script", _wants_language("اردو"), "ur")
    check("English", _wants_language("English"), "en")
    check("Roman Urdu for English", _wants_language("angrezi"), "en")
    # "she only speaks Urdu" is a fact about the child, not a request to switch.
    check("inside a sentence is not a request", _wants_language("she only speaks urdu"), None)
    check("an ordinary answer", _wants_language("yes"), None)


def test_restart_works_in_urdu_script(check):
    for word in ("دوبارہ", "پھر سے", "شروع", "منسوخ", "دوبارہ شروع کریں"):
        check(f"{word} starts again", _wants_restart(word), True)
    check("English still works", _wants_restart("start again"), True)
    check("Roman Urdu still works", _wants_restart("dobara"), True)
    check("inside a sentence does not", _wants_restart("should I stop the medicine"), False)
