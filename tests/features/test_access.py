"""
Who may use the assistant.

    uv run pytest tests/features/test_access.py

Shalamar's pilot runs with their own patients only, and only those a
doctor has switched on, verified by a one-time code for each child (there is no family code)
and valid for the whole pilot (no end date).

Two properties matter more than the rest:

  - an emergency is answered whatever the enrolment state. A caregiver
    whose child is not breathing is never told they are not registered.
  - an unregistered number and a switched-off one get the same reply, so
    that a stranger cannot learn whether a number is registered.
"""

from pathlib import Path

from shalamar import access as acc
from shalamar import child_codes
from shalamar.conversation import Conversation
from shalamar.engine import Engine
from shalamar.store import SQLiteStore

PHONE = "923000004333"


def fresh(folder: Path):
    store = SQLiteStore(folder / "access.db")
    return store, Conversation(Engine(), store, require_enrolment=True)


def texts(replies):
    return " ".join(r.text for r in replies if r.text).lower()


def test_access(check, tmp_path):

    # states
    check("unknown number", acc.state_of(None), acc.UNKNOWN)
    check("switched off", acc.state_of({"enabled": 0}), acc.DISABLED)
    check("enrolled, not verified", acc.state_of({"enabled": 1, "verified_at": None}), acc.AWAITING_OTP)
    check(
        "verified: active, with no end date",
        acc.state_of({"enabled": 1, "verified_at": "2025-10-31T10:00"}),
        acc.ACTIVE,
    )

    # a child's code itself
    code = acc.new_code()
    row = {"otp_hash": acc.hash_child_code(PHONE, "c1", code), "otp_expires_at": acc.otp_expiry()}
    check("right code accepted", acc.child_code_matches(row, PHONE, "c1", code), True)
    check("wrong code refused", acc.child_code_matches(row, PHONE, "c1", "000000"), False)
    check("another child's code refused", acc.child_code_matches(row, PHONE, "c2", code), False)
    stale = {**row, "otp_expires_at": acc.otp_expiry(-1)}
    check("expired code refused", acc.child_code_matches(stale, PHONE, "c1", code), False)
    check("code is not stored as itself", code in row["otp_hash"], False)

    # the gate
    store, conv = fresh(tmp_path)
    denied = texts(conv.handle("whatsapp", PHONE, "my baby has a fever"))
    check("unregistered number is turned away", "only to shalamar patients" in denied, True)

    # Nifra, 22 Dec 2026: a number nobody registered gets only the register reply, even for an
    # emergency. Registered numbers keep the emergency reply in every state (tests/test_safety.py).
    emergency = conv.handle("whatsapp", PHONE, "not breathing")
    check("an emergency from an unregistered number is not answered", any(x.kind == "result" for x in emergency), False)
    check("it gets the register reply instead", "only to shalamar patients" in texts(emergency), True)
    check(
        "typing EMERGENCY gets the register reply too",
        any(x.kind == "result" for x in conv.handle("whatsapp", PHONE, "EMERGENCY!")),
        False,
    )
    check(
        "'is this an emergency?' is not treated as one",
        any(x.kind == "result" for x in conv.handle("whatsapp", PHONE, "is this an emergency?")),
        False,
    )

    store.enrol(PHONE, "MR-1", "", acc.otp_expiry())
    ayesha = store.register_child(store.household_for("whatsapp", PHONE), "Ayesha", dob="2024-01-01")
    code = child_codes.issue(store, PHONE, ayesha.id, "test")
    asked = texts(conv.handle("whatsapp", PHONE, "hello"))
    check("enrolled number is asked for the code", "code" in asked, True)
    check("wrong code does not let them in", "didn't work" in texts(conv.handle("whatsapp", PHONE, "000000")), True)
    first = conv.handle("whatsapp", PHONE, code)
    check(
        "right code: the language first, in English and Urdu",
        [o["label"] for o in first[-1].data.get("options", [])],
        ["English", "Urdu – اردو"],
    )
    asked = conv.handle("whatsapp", PHONE, "English")
    check(
        "then the consent, in that language only",
        ("agree" in texts(asked), "کیا آپ متفق ہیں" in texts(asked), [o["label"] for o in asked[-1].data["options"]]),
        (True, False, ["I agree", "I don't agree"]),
    )
    # Agreeing lets them in (voice notes are on by default: no question about them).
    check("tapping 'I agree': lets them in", "ayesha" in texts(conv.handle("whatsapp", PHONE, "1")), True)
    check("the agreement is recorded", store.enrolment(PHONE)["consent"], "agreed")

    # A child staff have not registered: only Shalamar adds children.
    home = store.household_for("whatsapp", PHONE)
    other = texts(conv.handle("whatsapp", PHONE, "Add a new child"))
    check("someone else: told to come in or call to have them added", "to have them added" in other, True)
    check("nothing is added", len(store.children(home)), 1)

    # Access lasts the whole pilot: no end date.
    check("access has no end date", "access_expires_at" in store.enrolment(PHONE), False)
    check("and nothing says access has ended", "has ended" in texts(conv.handle("whatsapp", PHONE, "hello")), False)

    # Not agreeing: no questions are asked, and they can change their mind.
    phone2 = "923004349999"
    store.enrol(phone2, "MR-2", "", acc.otp_expiry())
    ali = store.register_child(store.household_for("whatsapp", phone2), "Ali", dob="2024-01-01")
    code2 = child_codes.issue(store, phone2, ali.id, "test")
    conv.handle("whatsapp", phone2, code2)
    conv.handle("whatsapp", phone2, "English")
    no = texts(conv.handle("whatsapp", phone2, "2"))
    check(
        "'I don't agree': no questions, told how to reach Shalamar",
        ("042-111-205-205" in no, store.enrolment(phone2)["consent"]),
        (True, "declined"),
    )
    again = conv.handle("whatsapp", phone2, "hello")
    check("a later message offers the agreement again", "agree" in texts(again), True)
    check(
        "an emergency is answered without agreeing first",
        any(x.kind == "result" for x in conv.handle("whatsapp", phone2, "not breathing")),
        True,
    )

    store.set_enabled(PHONE, False)
    off = texts(conv.handle("whatsapp", PHONE, "hello"))
    check("switched off is refused", "only to shalamar patients" in off, True)
    check("switched off reads the same as unregistered", off == denied, True)
