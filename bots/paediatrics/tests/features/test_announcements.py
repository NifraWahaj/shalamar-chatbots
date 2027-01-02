"""
Hospital announcements.

    uv run pytest tests/features/test_announcements.py

Staff with the Communications role send a notice to every family, one family, or one child's
family. It goes out like a staff message on the channel the family last wrote on, and is kept in
their conversation. A family outside WhatsApp's 24-hour window, not signed in, stopped by staff
or switched off is not sent to, and the reason is recorded. Nothing goes while the chatbot is
paused for everyone.
"""

from helpers import born, notice_subjects

from shalamar import announcements, permissions
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

EVERY = announcements.Sender(frozenset({"paediatrics"}))
STAFF = {"name": "Comms Test", "username": "comms"}
ACTIVE, OLD, NEW, STOPPED = "923000009001", "923000009002", "923000009003", "923000009004"


def family(store, phone, child, *, wrote_at=None, signed_in=True):
    registration.register(store, STAFF, phone, "", [{"name": child, "dob": born(36)}])
    if signed_in:
        store.grant_access(phone)
        for kid in store.children(store.household_for("phone", phone)):
            store.accept_child_code(kid.id)
    if wrote_at:
        store.log_message("whatsapp", phone, "in", text="hi")
        store.db.execute("UPDATE message SET at=? WHERE sender_id=? AND direction='in'", (wrote_at, phone))
        store.db.commit()


def test_announcements(check, tmp_path):
    store = SQLiteStore(tmp_path / "news.db")
    family(store, ACTIVE, "Ali", wrote_at="2099-01-01T00:00:00+00:00")
    family(store, OLD, "Bina", wrote_at="2000-01-01T00:00:00+00:00")
    family(store, NEW, "Chand", signed_in=False)
    family(store, STOPPED, "Dua", wrote_at="2099-01-01T00:00:00+00:00")
    store.hold(store.household_for("phone", STOPPED), "paediatrics", by="doctor", note="")

    reach = announcements.preview(store, EVERY, "all")
    check("all families are counted", reach["total"], 4)
    check("only a family that wrote in the last 24 hours is reached now", reach["sent"], 1)
    reasons = {b["status"]: b["count"] for b in reach["breakdown"]}
    check(
        "the others say why",
        reasons,
        {"sent": 1, "window": 1, "not_signed_in": 1, "stopped": 1},
    )

    out = announcements.send(store, EVERY, STAFF, "vaccination", "Free measles vaccination this week.", "all")
    check("sent", (out["ok"], out["sent"], out["total"]), (True, 1, 4))
    queued = store.take_outbox("whatsapp", ACTIVE)
    check("goes out like a staff message", len(queued), 1)
    check(
        "marked as from the hospital, with its type",
        queued[0]["text"],
        "Shalamar Hospital notice (Vaccination campaign):\nFree measles vaccination this week.",
    )
    check("nothing for the others", [store.take_outbox("whatsapp", p) for p in (OLD, NEW, STOPPED)], [[], [], []])
    check("kept in the history", announcements.history(store, EVERY)[0]["sent"], 1)
    check("recorded in the Audit Log", store.audit_between(None, None)[0]["action"], "announcement_sent")

    kid = store.children(store.household_for("phone", ACTIVE))[0]
    one = announcements.send(
        store, EVERY, STAFF, "advice", "Keep giving fluids.", "child", child_id=kid.id, subjects=notice_subjects(store)
    )
    check(
        "about one child: names them",
        store.take_outbox("whatsapp", ACTIVE)[0]["text"].startswith("Shalamar Hospital notice about Ali"),
        True,
    )
    check("about one child: only their family", one["total"], 1)

    check("an empty message is refused", "error" in announcements.send(store, EVERY, STAFF, "notice", " ", "all"), True)
    store.pause(by="admin", reason="maintenance")
    check(
        "nothing goes while paused for everyone",
        "error" in announcements.send(store, EVERY, STAFF, "notice", "Closed Friday.", "all"),
        True,
    )


def test_who_may_send(check):
    pol = permissions.agreed()
    check("a programme lead may send", "send_announcements" in pol.permissions(["programme_lead"]), True)
    check("doctors may not", "send_announcements" in pol.permissions(["doctor"]), False)
    check(
        "every role may open the training",
        all("view_training" in pol.permissions([r]) for r in pol.roles),
        True,
    )


def test_heading_is_free_text(check):
    from shalamar import announcements as ann

    check(
        "a heading staff choose",
        ann.message("Polio drive", "Saturday 9 to 2.", None),
        "Shalamar Hospital notice (Polio drive):\nSaturday 9 to 2.",
    )
    check("no heading", ann.message("", "Saturday 9 to 2.", None), "Shalamar Hospital notice:\nSaturday 9 to 2.")
    check(
        "an old type still reads as before",
        ann.message("vaccination", "x", None),
        "Shalamar Hospital notice (Vaccination campaign):\nx",
    )


def test_heading_in_the_family_language(check):
    """The opening line is the platform's, so it goes in the family's language; staff's words as written."""
    from shalamar import announcements as ann
    from shalamar import translation

    check(
        "a fixed heading, in Urdu",
        translation.say(ann.message("vaccination", "Free measles vaccination this week.", None), "ur"),
        "شالامار ہسپتال کا اعلان (ویکسینیشن مہم):\nFree measles vaccination this week.",
    )
    check(
        "about one child, in Punjabi",
        translation.say(ann.message("", "Bring the card.", "Ali"), "pa"),
        "Ali بارے شالامار ہسپتال ولوں اعلان:\nBring the card.",
    )
    check(
        "a heading staff chose stays as written",
        translation.say(ann.message("Polio drive", "x", None), "ur"),
        "شالامار ہسپتال کا اعلان (Polio drive):\nx",
    )
