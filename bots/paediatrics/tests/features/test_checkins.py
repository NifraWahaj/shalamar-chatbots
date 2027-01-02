"""Check-ins: the assistant checks back on a child sent home or seen today.

uv run pytest tests/features/test_checkins.py
"""

from datetime import UTC, datetime, timedelta

from helpers import born

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.follow_up import checkins as chk
from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore


def reply(sign, spec, given):
    if sign in given:
        v = given[sign]
        if isinstance(v, str):
            return v
        said_yes = v if spec.get("polarity", "yes") == "yes" else not v
        return "yes" if said_yes else "no"
    if spec.get("unit") == "temperature":
        return "not sure"
    if spec["type"] == "number":
        return "30" if sign == "breaths_per_minute" else "2"  # a normal count
    return "no" if spec.get("polarity", "yes") == "yes" else "yes"


def finish(conv, store, ch, phone, given, opening="she has fever since 2 days"):
    store.register_child(store.household_for(ch, phone), "Sana", dob=born(48))
    out = conv.greeting(ch, phone) + conv.handle(ch, phone, "yes") + conv.handle(ch, phone, opening)
    for _ in range(80):
        st = store.get_conversation(ch, phone)
        if st["stage"] in ("immunisation", "profile"):
            # the vaccine questions, just before a home-care or seen-today result
            out += conv.handle(ch, phone, "yes" if st["stage"] == "immunisation" else "no")
            continue
        if st["stage"] != "asking":
            break
        out += conv.handle(ch, phone, reply(st["pending"], conv.engine.signs[st["pending"]], given))
    return out


def test_checkins(check, tmp_path):

    tmp = tmp_path / "checkins.db"
    store = SQLiteStore(tmp)
    conv = Conversation(Engine(), store, require_enrolment=False)
    now = datetime.now(UTC)

    # A fever with a cold: home care, checked on in 3 days (IMNCI p.7, within Shalamar's 72 hours).
    out = finish(conv, store, "web", "w1", {"fever": True, "runny_nose": True})
    aid = store.get_conversation("web", "w1")["assessment_id"]
    ks = store.checkins_for(aid)
    check("a check-in is scheduled after home care", len(ks), 1)
    due = datetime.fromisoformat(ks[0]["due_at"])
    check("in 3 days", round((due - now).total_seconds() / 86400), 3)
    # Said in the result's one timing line (rulebook `result`), or on its own.
    told = [x.text or "" for x in out] + [
        ln for x in out if x.kind == "result" for ln in ((x.data or {}).get("follow_up") or {}).get("lines", [])
    ]
    check("the family is told", any("check on Sana in 3 days" in t for t in told), True)
    keys = [q["key"] for q in ks[0]["questions"]]
    check(
        "the danger signs are asked first, one each, then the fever questions",
        keys,
        [
            "able_to_drink_now",
            "vomits_everything_now",
            "fit_since_now",
            "sleepy_now",
            "stiff_neck_now",
            "fever_gone",
        ],
    )

    # Not due yet: nothing is sent.
    sent = []
    chk.run_due(store, conv, "web", lambda to, start: sent.append((to, start())), now=now)
    check("nothing is sent before it is due", sent, [])

    # Due: the opening and the first question go out.
    later = now + timedelta(days=3, minutes=1)
    chk.run_due(store, conv, "web", lambda to, start: sent.append((to, start())), now=later)
    check("sent when due", len(sent), 1)
    check("it opens with the child's name", "Checking on Sana" in sent[0][1][0].text, True)
    check("the conversation waits for the answers", store.get_conversation("web", "w1")["stage"], "checkin")

    # The drinking question has no picture or clip: "show picture" sends none, and it still waits.
    tapped = conv.handle("web", "w1", "show picture")
    check("no picture for a question without one", [x.kind for x in tapped if x.kind == "picture"], [])
    check("and the check-in still waits", store.get_conversation("web", "w1")["stage"], "checkin")
    conv.handle("web", "w1", "yes")  # able to drink
    for _ in range(3):
        conv.handle("web", "w1", "no")  # no vomiting everything, no fit, not unusually sleepy
    conv.handle("web", "w1", "no")  # no stiff neck
    out = conv.handle("web", "w1", "yes")  # fever gone
    check("improving: told to carry on", "getting better" in (out[0].text or ""), True)
    k = store.checkins_for(aid)[-1]
    check("recorded as answered and improving", (k["status"], k["outcome"]), ("answered", "green"))

    # Not improving: seen today.
    finish(conv, store, "web", "w2", {"fever": True, "runny_nose": True})
    aid2 = store.get_conversation("web", "w2")["assessment_id"]
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=later)
    for a in ("yes", "no", "no", "no", "no"):  # able to drink, no other danger sign, no stiff neck
        conv.handle("web", "w2", a)
    out = conv.handle("web", "w2", "no")  # fever not gone
    check("fever not gone: seen today", (out[0].kind, out[0].data.get("colour")), ("result", "yellow"))
    check("recorded as not improving", store.checkins_for(aid2)[-1]["outcome"], "yellow")

    # A danger sign now ends the check-in at once: emergency.
    finish(conv, store, "web", "w3", {"fever": True, "runny_nose": True})
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=later)
    out = conv.handle("web", "w3", "no")  # not able to drink
    check("a danger sign now: emergency straight away", out[0].data.get("colour"), "pink")
    check(
        "not sure on a danger sign is an emergency, as in the check",
        checkin_plan.score(
            [q for q in conv.engine.rules["checkins"]["general"] if q["key"] == "sleepy_now"], {"sleepy_now": None}
        ),
        "pink",
    )

    # Not sure counts as not improved, at most seen today.
    check(
        "not sure is at most seen today",
        checkin_plan.score([{"key": "a", "improved_if": "yes", "if_not": "pink"}], {"a": None}),
        "yellow",
    )

    # Emergency outcomes get no check-in.
    finish(conv, store, "web", "w4", {"fever": True, "stiff_neck": True})
    aid4 = store.get_conversation("web", "w4")["assessment_id"]
    check("no check-in after an emergency outcome", store.checkins_for(aid4), [])

    # WhatsApp, more than 24 hours after the family last wrote, no template: staff phone.
    finish(conv, store, "whatsapp", "923000008001", {"fever": True, "runny_nose": True})
    aid5 = store.get_conversation("whatsapp", "923000008001")["assessment_id"]
    chk.run_due(store, conv, "whatsapp", lambda to, start: sent.append(start()), now=later)
    k = store.checkins_for(aid5)[-1]
    check("outside WhatsApp's 24 hours with no template: phone the family", k["status"], "staff_call")
    check(
        "and it is in the audit log",
        store.db.execute("SELECT COUNT(*) FROM audit WHERE action='checkin_staff_call'").fetchone()[0] >= 1,
        True,
    )

    # Within 24 hours of the last message: sent as a normal message.
    finish(conv, store, "whatsapp", "923000008002", {"fever": True, "runny_nose": True})
    aid6 = store.get_conversation("whatsapp", "923000008002")["assessment_id"]
    store.update_checkin(store.checkins_for(aid6)[-1]["id"], due_at=now.isoformat(timespec="seconds"))
    chk.run_due(store, conv, "whatsapp", lambda to, start: start() and None, now=now + timedelta(minutes=1))
    check("within 24 hours: sent", store.checkins_for(aid6)[-1]["status"], "sent")

    # With a template: sent as the template; the next message starts the questions.
    finish(conv, store, "whatsapp", "923000008003", {"fever": True, "runny_nose": True})
    used = []
    chk.run_due(
        store,
        conv,
        "whatsapp",
        lambda to, start: start() and None,
        now=later,
        template=lambda to, name: used.append(name),
    )
    check("outside 24 hours with a template: the template goes", used, ["Sana"])
    out = conv.handle("whatsapp", "923000008003", "hi")
    check("their reply starts the questions", any(x.kind == "question" for x in out), True)

    # No reply within a day: marked, for staff.
    stale = later + timedelta(hours=25)
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=stale)
    finish(conv, store, "web", "w9", {"fever": True, "runny_nose": True})
    aid9 = store.get_conversation("web", "w9")["assessment_id"]
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=later)
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=stale)
    check("no reply within 24 hours: marked unanswered", store.checkins_for(aid9)[-1]["status"], "unanswered")

    # A newer outcome for the same child replaces the waiting check-in.
    finish(conv, store, "web", "w10", {"fever": True, "runny_nose": True})
    first = store.get_conversation("web", "w10")["assessment_id"]
    conv.handle("web", "w10", "start again")
    st = store.get_conversation("web", "w10")
    while st and (st["stage"] in ("identify", "opening", "asking")):
        if st["stage"] == "identify":
            conv.handle("web", "w10", "yes")
        elif st["stage"] == "opening":
            conv.handle("web", "w10", "cough")
        else:
            conv.handle("web", "w10", reply(st["pending"], conv.engine.signs[st["pending"]], {}))
        st = store.get_conversation("web", "w10")
    check("a newer outcome replaces the waiting check-in", store.checkins_for(first)[-1]["status"], "cancelled")


def test_a_checkin_cancelled_while_it_waits_for_the_family_is_not_sent(check, tmp_path):
    """The round reads the check-ins due, then waits for the family's own lock: a newer result in
    between cancels the check-in, and it is not sent after all."""
    from contextlib import contextmanager

    store = SQLiteStore(tmp_path / "cancelled.db")
    conv = Conversation(Engine(), store, require_enrolment=False)
    finish(conv, store, "web", "w1", {"fever": True, "runny_nose": True})
    aid = store.get_conversation("web", "w1")["assessment_id"]
    waiting = store.checkins_for(aid)[-1]["id"]

    @contextmanager
    def lock(_family):
        store.update_checkin(waiting, status="cancelled", note="a newer result")
        yield

    sent = []
    due = datetime.now(UTC) + timedelta(days=30)
    done = chk.run_due(store, conv, "web", lambda to, start: sent.append(start()), now=due, lock=lock)
    check("nothing is sent", (sent, done), ([], []))
    check("and it stays cancelled", store.get_checkin(waiting)["status"], "cancelled")


def test_answered_just_as_the_wait_ends(check, tmp_path, monkeypatch):
    """The family answers between the look for old check-ins and the closing of this one."""
    store = SQLiteStore(tmp_path / "just.db")
    conv = Conversation(Engine(), store, require_enrolment=False)
    finish(conv, store, "web", "w20", {"fever": True, "runny_nose": True})
    aid = store.get_conversation("web", "w20")["assessment_id"]
    now = datetime.now(UTC)
    store.update_checkin(store.checkins_for(aid)[-1]["id"], due_at=now.isoformat(timespec="seconds"))
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=now + timedelta(minutes=1))
    check("sent", store.checkins_for(aid)[-1]["status"], "sent")
    look = store.stale_checkins

    def answered_meanwhile(before):
        found = look(before)
        for c in found:
            store.update_checkin(c["id"], status="answered")
        return found

    monkeypatch.setattr(store, "stale_checkins", answered_meanwhile)
    chk.run_due(store, conv, "web", lambda to, start: start() and None, now=now + timedelta(hours=25))
    check("still answered", store.checkins_for(aid)[-1]["status"], "answered")
    titles = [r["title"] for r in store.db.execute("SELECT title FROM alert")]
    check("no false alert", "Check-in not answered" in titles, False)
