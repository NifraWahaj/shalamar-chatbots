"""Before an update (tools/update.py): new checks stop, families in the middle of one finish it, and
everyone told to wait is told when the chatbot is back. Those still in a check as the services are about
to stop are told that it is being updated, and staff are asked to phone any it could not be sent to.

uv run pytest tests/features/test_update.py
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from platform_phone import PHONE

import update
from shalamar import router, signup, staff_actions, translation, whatsapp

SECOND = "923000007902"
BACK_ON = signup.WORDS["availability"]["resumed_all"]
UPDATING = update.UPDATING


@pytest.fixture
def busy(phone, monkeypatch):
    """One family in the middle of a check, and one that has finished."""
    phone.clock = datetime.now(UTC)
    phone.ready({"sample"})
    phone.ready({"sample"}, SECOND)
    for number in (PHONE, SECOND):
        phone.say("menu", phone=number)
        phone.say("1", phone=number)
    phone.say("done", phone=SECOND)
    phone.waits, phone.sent = [], []  # waits for families to finish; what the WhatsApp service sent
    phone.sending = True

    def sleep(seconds):
        if seconds == update.LOOK_EVERY:
            phone.waits.append(seconds)
        elif phone.sending:
            phone.sent += [(q["sender_id"], q["text"]) for q in phone.store.take_outbox("whatsapp")]

    monkeypatch.setattr(update.time, "sleep", sleep)
    return phone


def alerts(phone) -> list[str]:
    return [a["detail"] for a in phone.store.alerts() if a["kind"] == "send_failed"]


def test_a_check_under_way_is_finished_and_no_other_starts(check, busy, capsys):
    check("the time runs out with one family still in a check", update.prepare(busy.store, 0), 0)
    check("and it says so", "1 family is still in a check" in capsys.readouterr().out, True)
    check("the family in a check carries on", busy.say("a cough"), ["Sample heard: a cough"])
    check("one that has finished starts no other", busy.say("hi", phone=SECOND), [router.NOT_AVAILABLE])
    check("the pause is on the staff pages", staff_actions.pause_state(busy.store)["paused"]["finishing"], True)
    check("the last answer still goes", busy.say("done"), ["Sample: finished"])
    check("then it is held like the others", busy.say("hi"), [router.NOT_AVAILABLE])
    check("nobody is waited for now", (update.prepare(busy.store, 30), busy.waits), (0, []))
    check("the update may go on", "No family is left to wait for" in capsys.readouterr().out, True)

    check("back on after the update", update.finish(busy.store), 0)
    told = busy.store.take_outbox("whatsapp")
    check("those told to wait hear of it once", sorted((q["sender_id"], q["text"]) for q in told),
          [(PHONE, BACK_ON), (SECOND, BACK_ON)])  # fmt: skip
    busy.say("menu", phone=SECOND)
    check("and can start a check", busy.say("1", phone=SECOND), ["Sample: first question"])


def test_it_waits_until_the_last_family_has_finished(check, busy, monkeypatch, capsys):
    monkeypatch.setattr(update.time, "sleep", lambda _s: busy.say("done"))
    check("it ends when they have", update.prepare(busy.store, 30), 0)
    said = capsys.readouterr().out
    check("in this order", [w in said for w in ("1 family is still in a check. Waiting", "No family is left to wait for")],
          [True, True])  # fmt: skip


def test_a_family_that_left_its_check_is_not_waited_for(check, busy):
    busy.later(-1)
    busy.say("a cough")  # last answered an hour ago
    check("no waiting", (update.prepare(busy.store, 30), busy.waits), (0, []))
    check("but it may carry on if it comes back", busy.say("fever"), ["Sample heard: fever"])
    busy.later(-9)
    busy.say("fever")  # and now ten hours ago
    check("not a day later", busy.say("hello"), [router.NOT_AVAILABLE])


def test_a_pause_made_by_staff_is_left_alone(check, busy, capsys):
    staff_actions.pause_everyone(busy.store, "clinical_rules", "Dr Lead")
    check("the update may go on at once", (update.prepare(busy.store, 30), busy.waits), (0, []))
    check("nobody carries on under it", busy.say("a cough"), [router.NOT_AVAILABLE])
    check("and it is not ended for them", (update.finish(busy.store), bool(busy.store.paused())), (1, True))
    check("they are told who made it", "Dr Lead" in capsys.readouterr().out, True)


def test_one_chatbots_own_pause_holds_its_families(check, busy):
    staff_actions.pause_everyone(busy.store, "clinical_rules", "Dr Lead", programme="sample")
    update.prepare(busy.store, 0)
    check("even in the middle of a check", busy.say("a cough"), [router.NOT_AVAILABLE])


def test_staff_turning_it_back_on_stops_the_update(check, busy, monkeypatch, capsys):
    monkeypatch.setattr(update.time, "sleep", lambda _s: staff_actions.resume_everyone(busy.store, "Admin"))
    check("it says not to update", update.prepare(busy.store, 30), 1)
    check("in words", "Do not update" in capsys.readouterr().out, True)


def test_a_family_still_in_a_check_is_told_before_the_services_stop(check, busy, capsys):
    update.prepare(busy.store, 0)
    check("only the one still in a check", busy.sent, [(PHONE, UPDATING)])
    said = capsys.readouterr().out
    check(
        "in this order", said.index("still in a check.") < said.index("Families told: 1.") < said.index("Go on"), True
    )
    row = busy.store.db.execute("SELECT text, programme FROM message ORDER BY id DESC LIMIT 1").fetchone()
    check("staff see it in the conversation", tuple(row), (UPDATING, "sample"))
    check("it has not written since, so the staff pages do not count it",
          staff_actions.pause_state(busy.store)["paused"]["wrote"], 0)  # fmt: skip
    update.prepare(busy.store, 0)
    check("once, however often it is run", len(busy.sent), 1)
    update.finish(busy.store)
    check("told when it is back", [(q["sender_id"], q["text"]) for q in busy.store.take_outbox("whatsapp")],
          [(PHONE, BACK_ON)])  # fmt: skip
    check("and carries on", busy.say("a cough"), ["Sample heard: a cough"])


def test_a_quiet_family_is_told_too(check, busy):
    busy.later(-1)
    busy.say("a cough")  # last answered an hour ago: not waited for
    update.prepare(busy.store, 30)
    check("told, without waiting", (busy.sent, busy.waits), ([(PHONE, UPDATING)], []))


def test_one_that_left_its_check_long_ago_is_not_told(check, busy):
    busy.later(-7)
    busy.say("a cough")
    update.prepare(busy.store, 30)
    check("nothing sent", busy.sent, [])


def test_in_the_familys_language(check, busy):
    busy.store.set_family_language(PHONE, "ur")
    update.prepare(busy.store, 0)
    check("Urdu", busy.sent, [(PHONE, translation.say(UPDATING, "ur"))])
    check("not the English", busy.sent[0][1] == UPDATING, False)


def test_a_pause_made_by_staff_does_not_leave_them_untold(check, busy):
    staff_actions.pause_everyone(busy.store, "clinical_rules", "Dr Lead")
    update.prepare(busy.store, 0)
    check("told", busy.sent, [(PHONE, UPDATING)])
    staff_actions.resume_everyone(busy.store, "Dr Lead")
    check("and told when staff turn it back on", [q["text"] for q in busy.store.take_outbox("whatsapp")], [BACK_ON])


def test_not_one_staff_stopped_or_withdrew(check, busy):
    busy.store.hold(busy.store.family_of("whatsapp", PHONE), "sample", by="staff")
    update.prepare(busy.store, 0)
    check("stopped", busy.sent, [])
    busy.store.release(busy.store.family_of("whatsapp", PHONE), "sample")
    busy.store.set_consent(PHONE, "sample", "withdrawn")
    update.prepare(busy.store, 0)
    check("withdrawn", (busy.sent, alerts(busy)), ([], []))


def test_outside_whatsapps_24_hours_staff_phone(check, busy, capsys):
    busy.store.db.execute("UPDATE message SET at=? WHERE sender_id=?",
                          ((datetime.now(UTC) - timedelta(hours=25)).isoformat(), PHONE))  # fmt: skip
    update.prepare(busy.store, 0)
    check("nothing sent", busy.sent, [])
    check("staff are asked to phone", ["over 24 hours" in a and "Phone the family" in a for a in alerts(busy)], [True])
    check("whoever updates is told", "Families NOT told: 1" in capsys.readouterr().out, True)


def test_one_whatsapp_refuses_is_reported(check, busy, monkeypatch, capsys):
    def sleep(_seconds):
        for _ in busy.store.take_outbox("whatsapp"):
            whatsapp._record_failure(busy.store, PHONE, "Meta error 400")

    monkeypatch.setattr(update.time, "sleep", sleep)
    update.prepare(busy.store, 0)
    said = capsys.readouterr().out
    check("counted as not told", ("Families told: 0" in said, "Families NOT told: 1" in said), (True, True))
    check("staff are asked to phone, once", len(alerts(busy)), 1)


def test_nothing_is_left_to_go_after_the_update(check, busy, capsys):
    """The WhatsApp service is not running: the message would otherwise go once it starts again."""
    busy.sending = False
    check("the update is not held up", update.prepare(busy.store, 0), 0)
    check("taken back", busy.store.outbox_waiting("whatsapp"), [])
    check("staff are asked to phone", ["did not send it" in a for a in alerts(busy)], [True])
    check("whoever updates is told", "Families NOT told: 1" in capsys.readouterr().out, True)
    busy.sending = True
    update.prepare(busy.store, 0)
    check("run again once it is back, it goes", busy.sent, [(PHONE, UPDATING)])


def test_it_says_what_to_do_in_an_emergency(check):
    for language in ("en", "ur"):
        said = translation.say(UPDATING, language)
        check(f"1122 and Shalamar's number ({language})", ("1122" in said, "042-111-205-205" in said), (True, True))
