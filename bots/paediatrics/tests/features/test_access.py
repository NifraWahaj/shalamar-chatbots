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

from helpers import Chat

from shalamar import access as acc
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000004333"


def fresh(folder: Path):
    store = SQLiteStore(folder / "access.db")
    return store, Chat(Conversation(Engine(), store, require_enrolment=True))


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

    # a child's code itself (kept by the platform, src/shalamar/codes.py)
    from shalamar import codes as platform_codes

    kept = SQLiteStore(tmp_path / "codes.db")
    code = platform_codes.issue(kept, "paediatrics", "c1", PHONE, "test")
    row = kept.code("paediatrics", "c1")
    check("right code accepted", [r["subject"] for r in platform_codes.matching(kept, PHONE, code)], ["c1"])
    check("wrong code refused", platform_codes.matching(kept, PHONE, "000000" if code != "000000" else "111111"), [])
    check("another child's code refused", row["otp_hash"] == acc.hash_code(PHONE, "c2", code), False)
    check("from another number refused", platform_codes.matching(kept, "923009998877", code), [])
    kept.set_code("paediatrics", "c1", row["otp_hash"], acc.otp_expiry(-1), phone=PHONE)
    check("expired code refused", platform_codes.matching(kept, PHONE, code), [])
    check("code is not stored as itself", code in row["otp_hash"], False)

    # the gate
    store, conv = fresh(tmp_path)
    denied = texts(conv.handle("whatsapp", PHONE, "my baby has a fever"))
    check("unregistered number is turned away", "only to shalamar patients" in denied, True)

    # A number nobody registered gets only the register reply, even for an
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

    store.enrol(PHONE, "MR-1", "", acc.otp_expiry(), programmes={"paediatrics"})
    ayesha = store.register_child(store.household_for("whatsapp", PHONE), "Ayesha", dob="2024-01-01")
    code = child_codes.issue(store, PHONE, ayesha.id, "test")
    asked = texts(conv.handle("whatsapp", PHONE, "hello"))
    check("enrolled number is asked for the code", "code" in asked, True)
    check("wrong code does not let them in", "didn't work" in texts(conv.handle("whatsapp", PHONE, "000000")), True)
    first = conv.handle("whatsapp", PHONE, code)
    check(
        "right code: the language first",
        [o["label"] for o in first[-1].data.get("options", [])],
        ["English", "Urdu – اردو", "Punjabi – پنجابی"],
    )
    asked = conv.handle("whatsapp", PHONE, "English")
    check(
        "then the consent, in that language only",
        ("agree" in texts(asked), "کیا آپ متفق ہیں" in texts(asked), [o["label"] for o in asked[-1].data["options"]]),
        (True, False, ["I agree", "I don't agree"]),
    )
    study = conv.handle("whatsapp", PHONE, "1")
    check("tapping 'I agree': then the study, optional", "research study" in texts(study), True)
    check("the agreement is recorded", store.consent(PHONE, "paediatrics"), "agreed")
    check("yes to the study: lets them in", "ayesha" in texts(conv.handle("whatsapp", PHONE, "1")), True)
    check("and is recorded", store.study(PHONE, "paediatrics"), True)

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
    store.enrol(phone2, "MR-2", "", acc.otp_expiry(), programmes={"paediatrics"})
    ali = store.register_child(store.household_for("whatsapp", phone2), "Ali", dob="2024-01-01")
    code2 = child_codes.issue(store, phone2, ali.id, "test")
    conv.handle("whatsapp", phone2, code2)
    conv.handle("whatsapp", phone2, "English")
    no = texts(conv.handle("whatsapp", phone2, "2"))
    check(
        "'I don't agree': no questions, told how to reach Shalamar",
        ("042-111-205-205" in no, store.consent(phone2, "paediatrics")),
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


def test_a_number_never_gets_the_same_code_twice(check, tmp_path, monkeypatch):
    """Codes for different programmes, or children, on one number are never the same while both
    wait (src/shalamar/codes.py): a code sent is never two subjects' at once."""
    from shalamar import codes as platform_codes

    store = SQLiteStore(tmp_path / "unique.db")
    draws = iter(["111111", "111111", "111111", "222222", "111111"])
    monkeypatch.setattr(acc, "new_code", lambda: next(draws))
    first = platform_codes.issue(store, "paediatrics", "child-a", PHONE, "test")
    second = platform_codes.issue(store, "another", "patient-b", PHONE, "test")
    check("the first code", first, "111111")
    check("the second drawn again until it differs", second, "222222")
    check(
        "each code is its own subject's",
        [r["subject"] for r in platform_codes.matching(store, PHONE, second)],
        ["patient-b"],
    )
    store.accept_code("paediatrics", "child-a")
    third = platform_codes.issue(store, "another", "patient-c", PHONE, "test")
    check("a code already used no longer counts", third, "111111")
