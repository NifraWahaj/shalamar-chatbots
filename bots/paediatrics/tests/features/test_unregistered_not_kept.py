"""What a number nobody registered writes is not kept: only that it wrote, and when.

uv run pytest tests/features/test_unregistered_not_kept.py
"""

from helpers import Chat, e

from shalamar.chatlog import NOT_KEPT
from shalamar_paediatrics import registration
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"
STRANGER = "923009990001"
FAMILY = "923009990002"


def texts(store, number):
    rows = store.db.execute("SELECT direction, text FROM message WHERE sender_id=? ORDER BY id", (number,)).fetchall()
    return [(r[0], r[1]) for r in rows]


def test_an_unregistered_number_gets_its_reply_but_its_words_are_not_kept(check, tmp_path):
    store = SQLiteStore(tmp_path / "u.db")
    conv = Conversation(e, store, require_enrolment=True)
    out = conv.handle(CH, STRANGER, "my son Ali has a fever, MR 12345")
    check("still answered", "registered" in " ".join(r.text or "" for r in out), True)
    kept = texts(store, STRANGER)
    check("the message is recorded as having come", kept[0], ("in", NOT_KEPT))
    check("nothing it wrote is kept anywhere", any("Ali" in (t or "") for _, t in kept), False)


def test_an_emergency_from_an_unregistered_number_gets_only_the_register_reply(check, tmp_path):
    """Nifra, 22 Dec 2026: a number nobody registered gets only "please register", even for an
    emergency, and staff are not alerted."""
    store = SQLiteStore(tmp_path / "u.db")
    conv = Conversation(e, store, require_enrolment=True)
    out = conv.handle(CH, STRANGER, "my baby Sara is not breathing")
    check("no emergency reply", [r for r in out if r.kind == "result"], [])
    check("the register reply", "registered" in " ".join(r.text or "" for r in out), True)
    audit = store.db.execute("SELECT action FROM audit WHERE action='emergency_bypass'").fetchall()
    check("no emergency audit line", audit, [])
    alerts = store.db.execute("SELECT COUNT(*) FROM alert").fetchone()[0]
    check("no staff alert", alerts, 0)
    rows = store.db.execute("SELECT text, data FROM message WHERE sender_id=?", (STRANGER,)).fetchall()
    check("not kept either", any("Sara" in f"{r[0]}{r[1]}" for r in rows), False)


def test_a_voice_note_from_an_unregistered_number_gets_only_the_register_reply(check, tmp_path):
    store = SQLiteStore(tmp_path / "u.db")
    conv = Conversation(e, store, require_enrolment=True)
    out = conv.unreadable(CH, STRANGER, "sent a voice note", "Please type.", urgent="call 1122")
    said = " ".join(r.text or "" for r in out)
    check("the register reply", "registered" in said, True)
    check("no 1122 line", "1122" in said, False)


def test_a_number_waiting_for_its_code_still_gets_the_emergency_reply(check, tmp_path):
    store = SQLiteStore(tmp_path / "u.db")
    conv = Conversation(e, store, require_enrolment=True)
    registration.register(store, {"name": "N", "username": "n"}, FAMILY, "", [{"name": "Zara", "dob": "2024-01-01"}])
    out = conv.handle(CH, FAMILY, "my baby is not breathing")
    check("the emergency reply", [r.data.get("colour") for r in out if r.kind == "result"], ["pink"])


def test_a_registered_familys_words_are_still_kept(check, tmp_path):
    store = SQLiteStore(tmp_path / "u.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))  # sign-up, then the chatbot
    code = registration.register(
        store, {"name": "N", "username": "n"}, FAMILY, "", [{"name": "Zara", "dob": "2024-01-01"}]
    )
    conv.handle(CH, FAMILY, code["codes"][0]["code"])
    # Before the consent, only that a code was sent and that it was right (chatlog.BEFORE_CONSENT).
    check("the code: whether it was right, never the code", texts(store, FAMILY)[0], ("in", "(sent a code: accepted)"))
    for said in ("English", "I agree"):
        conv.handle(CH, FAMILY, said)
    conv.handle(CH, FAMILY, "he has a cough")
    check("after the consent, kept as written", ("in", "he has a cough") in texts(store, FAMILY), True)
