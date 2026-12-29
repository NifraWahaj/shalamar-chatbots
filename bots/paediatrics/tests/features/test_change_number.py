"""
A family's number can be corrected.

    uv run pytest tests/features/test_change_number.py

Staff could already correct a child's name, date of birth and MR number, and switch a number's
access on and off, but nothing could change the number itself. A family has one
number, so one wrong digit at registration sends every code to a stranger and leaves the real
family unreachable; the only remedy was to remove the family and register them again, losing
the children and their history.

The children were entered by staff against an MR number, so they belong to the family whatever
number reaches them: the number moves and the records stay. The audit log does not move - it
is a chain of hashes - so the old number stays in the history with an entry saying where it
went. Anything that lets the wrong phone back in is deleted, not moved.
"""

from helpers import Chat, e, paediatric_calls

from shalamar import audit_log, numbers
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

WRONG = "923000007777"  # the digit staff typed
RIGHT = "923000007778"  # the family's real number
OTHER = "923000006666"
STAFF = {"name": "Nurse Test", "username": "nurse"}


def test_a_wrong_digit_can_be_corrected(check, tmp_path):
    store = SQLiteStore(tmp_path / "num.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    registration.register(store, STAFF, WRONG, "MR-100", [{"name": "Ali", "dob": "2023-01-01"}])
    store.grant_access(WRONG)
    store.set_consent(WRONG, "paediatrics", "agreed")
    store.set_study(WRONG, "paediatrics", True)
    store.set_family_language(WRONG, "ur")
    home = store.household_for("phone", WRONG)
    for kid in store.children(home):
        store.accept_child_code(kid.id)
    conv.handle("whatsapp", WRONG, "hi")  # something on the record under the wrong number

    done = numbers.change_number(store, STAFF, WRONG, RIGHT)
    check("corrected", done.get("ok"), True)
    check("staff are told the codes have to go out again", done.get("reissue_codes"), True)

    check("the old number is gone", store.enrolment(WRONG), None)
    check("the new one is registered", (store.enrolment(RIGHT) or {}).get("mr_number"), "MR-100")
    check("the same household", store.household_for("phone", RIGHT), home)
    check("the child is still there", [k.label for k in store.children(home)], ["Ali"])
    check("their language came with them", store.family_language(RIGHT), "ur")
    check("and their consent", store.consent(RIGHT, "paediatrics"), "agreed")

    entries = store.audit_between(None, None)
    check(
        "the change is on the record, with the number it was",
        [r["detail"] for r in audit_log.rows(store, paediatric_calls(store)) if r["action"] == "family_number_changed"],
        [f"Was {WRONG}"],
    )
    check(
        "the log keeps the family by its id, so its earlier entries stay with it, and the chain holds",
        (all(not a["sender_id"] for a in entries), store.verify_audit()["ok"]),
        (True, True),
    )


def test_what_it_refuses(check, tmp_path):
    store = SQLiteStore(tmp_path / "num2.db")
    registration.register(store, STAFF, WRONG, "MR-100", [{"name": "Ali", "dob": "2023-01-01"}])
    registration.register(store, STAFF, OTHER, "MR-200", [{"name": "Sara", "dob": "2022-05-05"}])

    check(
        "a number already registered to someone else",
        "already registered" in numbers.change_number(store, STAFF, WRONG, OTHER).get("error", ""),
        True,
    )
    check(
        "half a number",
        "in full" in numbers.change_number(store, STAFF, WRONG, "0300 12").get("error", ""),
        True,
    )
    check(
        "the number it already is",
        "already on the record" in numbers.change_number(store, STAFF, WRONG, WRONG).get("error", ""),
        True,
    )
    check("and the family is untouched", (store.enrolment(WRONG) or {}).get("mr_number"), "MR-100")


def test_staff_can_change_a_family_s_language(check, tmp_path):
    store = SQLiteStore(tmp_path / "lang.db")
    registration.register(store, STAFF, WRONG, "MR-100", [{"name": "Ali", "dob": "2023-01-01"}])
    store.set_family_language(WRONG, "ur")

    check("set", numbers.set_language(store, STAFF, WRONG, "en").get("ok"), True)
    check("changed", store.family_language(WRONG), "en")
    check("only the two we have", "English or Urdu" in numbers.set_language(store, STAFF, WRONG, "fr")["error"], True)
    check("it shows on the family's row", registration.family(store, WRONG)["language"], "en")
