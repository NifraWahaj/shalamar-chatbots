"""The chatbot paused for every family at once, from System status.

    uv run pytest tests/features/test_pause_all.py

While paused, a family who writes is told each time, politely, that the chatbot is not available;
an emergency included; check-ins wait. Turned back on, the families who wrote are
told once that it is available again, and everything carries on as before.
"""

from datetime import UTC, datetime, timedelta

from helpers import OnWhatsApp, router_for

from shalamar import signup, staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.follow_up import checkins
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

CH, SANA_MUM, ALI_MUM = "whatsapp", "923000006001", "923000006002"


def test_pause_all(check, tmp_path):

    store = SQLiteStore(tmp_path / "pause.db")
    e = Engine()
    rules = {**e.rules["availability"], **signup.WORDS["availability"]}  # resumed_all is the platform's
    conv = OnWhatsApp(Conversation(e, store, require_enrolment=False))
    store.register_child(store.household_for("phone", SANA_MUM), "Sana", dob="2024-01-01")
    store.register_child(store.household_for("phone", ALI_MUM), "Ali", dob="2023-01-01")
    conv.greeting(CH, SANA_MUM)
    conv.handle(CH, SANA_MUM, "yes")
    conv.handle(CH, SANA_MUM, "she has fever")
    state_before = store.get_conversation(CH, SANA_MUM)

    check("a reason is needed", "error" in staff_actions.pause_everyone(store, "", "Admin"), True)
    check(
        "Other needs the administrator's own words",
        staff_actions.pause_everyone(store, "other", "Admin", note="   ")["error"],
        "Enter the reason for pausing.",
    )
    check(
        "a note is kept short",
        "error" in staff_actions.pause_everyone(store, "maintenance", "Admin", note="x" * 301),
        True,
    )
    check("only the agreed reasons", "error" in staff_actions.pause_everyone(store, "lunch", "Admin"), True)
    out = staff_actions.pause_everyone(store, "maintenance", "Admin", note="  new rules\n going in ")
    check(
        "the note is kept, tidied, and recorded with the reason",
        (out["paused"]["paused"]["note"], store.audit_between(None, None, 1)[0]["detail"]),
        ("new rules going in", "Planned update or maintenance (new rules going in) by Admin"),
    )
    check(
        "paused, with the reason in staff's words",
        (out.get("ok"), out["paused"]["paused"]["reason_label"]),
        (True, "Planned update or maintenance"),
    )
    check("pausing twice is refused", "error" in staff_actions.pause_everyone(store, "maintenance", "Admin"), True)

    reply = conv.handle(CH, SANA_MUM, "no")
    check("a family mid-check is told it is not available", [x.text for x in reply], [rules["paused_all"]])
    check("the reason is never told to the family", "maintenance" in reply[0].text.lower(), False)
    check(
        "and told again if they write again",
        [x.text for x in conv.handle(CH, SANA_MUM, "hello?")],
        [rules["paused_all"]],
    )
    check("what they wrote is kept", store.messages(state_before["assessment_id"])[-2]["text"], "hello?")
    check("their place in the check is kept", store.get_conversation(CH, SANA_MUM)["pending"], state_before["pending"])
    reply = conv.handle(CH, SANA_MUM, "she is not breathing")
    check("an emergency too: only that", [x.text for x in reply], [rules["paused_all"]])
    check("and no emergency alert", [a["kind"] for a in store.alerts()].count("emergency"), 0)
    check("staff are alerted that a family wrote", [a["kind"] for a in store.alerts()].count("paused_writing"), 1)
    check("System status counts the families who wrote", staff_actions.pause_state(store)["paused"]["wrote"], 1)

    # A check-in that falls due while paused waits; it is not sent, cancelled or phoned.
    aid = state_before["assessment_id"]
    child = store.get_conversation(CH, SANA_MUM)["child_id"]
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat(timespec="seconds")
    cid = store.add_checkin(aid, CH, SANA_MUM, child, past, e.rules["checkins"]["default"]["questions"])
    check(
        "check-ins wait while paused",
        (router_for(conv.conv).run_round("paediatrics"), store.get_checkin(cid)["status"]),
        ([], "scheduled"),
    )

    out = staff_actions.resume_everyone(store, "Admin")
    check(
        "turned back on: only the family who wrote is told, once",
        (out.get("told"), [(q["sender_id"], q["text"]) for q in store.take_outbox(CH)]),
        (1, [(SANA_MUM, rules["resumed_all"])]),
    )
    check("turning on twice is refused", "error" in staff_actions.resume_everyone(store, "Admin"), True)
    sent = []
    # A check-in never replaces a check under way (checkins._busy): the family finishes theirs first.
    store.save_conversation(CH, SANA_MUM, stage="done", pending=None)
    check(
        "the waiting check-in goes out now",
        (bool(checkins.run_due(store, conv, CH, lambda to, start: start() and sent.append(to))), sent),
        (True, [SANA_MUM]),
    )
    store.update_checkin(cid, status="cancelled", note="test")
    check("the other family is greeted again", bool(conv.greeting(CH, ALI_MUM)), True)

    acts = [
        row[0]
        for row in store.db.execute(
            "SELECT action FROM audit WHERE action IN ('paused_all', 'resumed_all') ORDER BY id"
        )
    ]
    check("both recorded in the Audit Log", acts, ["paused_all", "resumed_all"])

    staff_actions.pause_everyone(store, "pilot_paused", "Admin")
    check(
        "paused again: the same family is told again (a new pause)",
        [x.text for x in conv.handle(CH, SANA_MUM, "hi")],
        [rules["paused_all"]],
    )
    staff_actions.resume_everyone(store, "Admin")
