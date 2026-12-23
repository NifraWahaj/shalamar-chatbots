"""What the conversation log keeps of an emergency typed after a family's code but before they
agree to the consent (Nifra, 23 Dec 2026): the chatbot answers it first, and staff are alerted as
for any emergency, but the family's words are not kept in the log until they have agreed.

    uv run pytest bots/paediatrics/tests/features/test_before_consent_log.py
"""

from helpers import Chat, e

from shalamar import chatlog
from shalamar_paediatrics import registration
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
PHONE = "923000009301"
STAFF = {"name": "Nurse Test", "username": "nurse"}


def _came_in(store) -> list[str]:
    return [r[0] for r in store.db.execute("SELECT text FROM message WHERE direction='in' ORDER BY id")]


def test_an_emergency_before_consent(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    code = registration.register(store, STAFF, PHONE, "", [{"name": "Ali", "dob": "2024-01-01"}])["codes"][0]["code"]
    conv.handle(CH, PHONE, code)
    replies = conv.handle(CH, PHONE, "my child is not breathing")
    check("the emergency answer is given", [r.kind for r in replies], ["result"])
    came_in = _came_in(store)
    check("the family's words are not in the log", "my child is not breathing" in came_in, False)
    check("only that they wrote", came_in[-1], chatlog.BEFORE_CONSENT)
    out = [r[0] for r in store.db.execute("SELECT kind FROM message WHERE direction='out' ORDER BY id")]
    check("the answer they were sent is kept", out[-1], "result")
    alerts = [a for a in store.alerts() if a["kind"] == "emergency"]
    check("staff are alerted", len(alerts), 1)
    check("the alert names no words of theirs", "not breathing" in f"{alerts[0]['title']} {alerts[0]['detail']}",
          False)  # fmt: skip
    history = [r[0] for r in store.db.execute("SELECT words FROM family_history")]
    check("nor in the family's history", any("breathing" in w for w in history), False)
    check("the Audit Log still records the emergency", store.db.execute(
        "SELECT COUNT(*) FROM audit WHERE action='emergency_bypass'").fetchone()[0], 1)  # fmt: skip
    check("still asked the consent afterwards", store.consent(PHONE, "paediatrics"), None)
