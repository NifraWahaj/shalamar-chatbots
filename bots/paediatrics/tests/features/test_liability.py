"""The liability line: in full in the consent, short on every result.

    uv run pytest tests/features/test_liability.py

Every result ends with it: a check's result, an emergency told at once (emergency words, an
injury), and a check-in's outcome, whether better or not.
"""

from datetime import UTC, datetime, timedelta

from helpers import Chat, as_messages, e
from test_checkins import finish

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.follow_up import checkins as chk
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore
from shalamar_paediatrics.wording import items as paediatric_items

CH = "whatsapp"
FULL = "Shalamar Hospital is not responsible for decisions made on its advice alone"
SHORT = e.rules["result"]["footer"]
# An emergency already says to come now: its footer is the first sentence only.
SHORT_EMERGENCY = e.rules["result"]["footer_emergency"]


def text(replies) -> str:
    # The words only: a location pin after a result is not text.
    return "\n".join(
        m.get("text", {}).get("body", "") or str(m) for m in as_messages(replies) if m.get("type") != "location"
    )


def test_in_the_consent(check, tmp_path):
    store = SQLiteStore(tmp_path / "c.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    out = registration.register(
        store, {"name": "D", "username": "d"}, "03000004333", "MR-1", [{"name": "Ali", "dob": "2024-01-01"}]
    )
    conv.handle(CH, "923000004333", out["codes"][0]["code"])
    conv.handle(CH, "923000004333", "English")
    # Said in full straight after agreeing (the consent itself is kept short).
    asked = conv.handle(CH, "923000004333", "I agree")
    check("the consent says it in full", FULL in text(asked), True)
    check("and that it does not replace a doctor", "does not diagnose or replace a doctor" in text(asked), True)


def test_on_a_result(check, tmp_path):
    store = SQLiteStore(tmp_path / "r.db")
    conv = Conversation(e, store, require_enrolment=False)
    out = finish(conv, store, CH, "923000000101", {"cough_or_difficult_breathing": True})
    result = next(r for r in out if r.kind == "result")
    check("a check's result ends with it", paediatric_items.result_text(result.data).rstrip().endswith(SHORT), True)


def test_on_an_emergency_told_at_once(check, tmp_path):
    store = SQLiteStore(tmp_path / "e.db")
    conv = Conversation(e, store, require_enrolment=False)
    check(
        "emergency words", text(conv.handle(CH, "923000000102", "she is not breathing")).endswith(SHORT_EMERGENCY), True
    )
    store.register_child(store.household_for(CH, "923000000103"), "Sana", dob="2023-01-01")
    conv.greeting(CH, "923000000103")
    conv.handle(CH, "923000000103", "yes")
    check("an injury", text(conv.handle(CH, "923000000103", "she fell off the bed")).endswith(SHORT_EMERGENCY), True)


def test_on_a_checkin_outcome(check, tmp_path):
    store = SQLiteStore(tmp_path / "k.db")
    conv = Conversation(e, store, require_enrolment=False)
    later = datetime.now(UTC) + timedelta(days=4)
    # On the web app: a WhatsApp check-in after 24 hours needs an approved template.
    for phone, better, what in (("w1", True, "getting better"), ("w2", False, "not better")):
        finish(conv, store, "web", phone, {"fever": True, "runny_nose": True})
        aid = store.get_conversation("web", phone)["assessment_id"]
        questions = store.checkins_for(aid)[0]["questions"]
        chk.run_due(store, conv, "web", lambda to, start: start() and None, now=later)
        out = []
        for q in questions:
            if store.get_conversation("web", phone)["stage"] != "checkin":
                break
            improved = q["improved_if"] == "yes"
            out = conv.handle("web", phone, "yes" if improved == better else "no")
        check(f"a check-in outcome ({what}) ends with it", text(out).rstrip().endswith(SHORT), True)
