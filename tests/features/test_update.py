"""Before an update (tools/update.py): new checks stop, families in the middle of one finish it, and
everyone told to wait is told when the chatbot is back.

uv run pytest tests/features/test_update.py
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from platform_phone import PHONE

import update
from shalamar import router, signup, staff_actions

SECOND = "923000007902"
BACK_ON = signup.WORDS["availability"]["resumed_all"]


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
    phone.waits = []
    monkeypatch.setattr(update.time, "sleep", phone.waits.append)
    return phone


def test_a_check_under_way_is_finished_and_no_other_starts(check, busy, capsys):
    check("the time runs out with one family still in a check", update.prepare(busy.store, 0), 0)
    check("and it says so", "1 family is still in a check" in capsys.readouterr().out, True)
    check("the family in a check carries on", busy.say("a cough"), ["Sample heard: a cough"])
    check("one that has finished starts no other", busy.say("hi", phone=SECOND), [router.NOT_AVAILABLE])
    check("the pause is on the staff pages", staff_actions.pause_state(busy.store)["paused"]["finishing"], True)
    check("the last answer still goes", busy.say("done"), ["Sample: finished"])
    check("then it is held like the others", busy.say("hi"), [router.NOT_AVAILABLE])
    check("nobody is waited for now", (update.prepare(busy.store, 30), busy.waits), (0, []))
    check("the update may go on", "No family is in a check" in capsys.readouterr().out, True)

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
    check("in this order", [w in said for w in ("1 family is still in a check. Waiting", "No family is in a check")],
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
