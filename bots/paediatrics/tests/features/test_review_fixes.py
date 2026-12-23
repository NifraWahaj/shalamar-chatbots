"""
Found in a code review: an emergency typed in the chat alerts staff, a check-in waits
for a check under way instead of replacing it, a check-in template Meta refuses is a call for
staff, a registered child who has turned 5 is not checked, the WhatsApp bot will not send
to families without the app secret, a mixed answer to a danger sign is asked again, each
check-in question has its own button token, "21 days" is 21 days, and a breath count over part
of a minute is asked again.

    uv run pytest tests/features/test_review_fixes.py
"""

import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from helpers import CH, e, router_for

from shalamar import whatsapp
from shalamar_paediatrics import checkins as chk
from shalamar_paediatrics.ages import parse_duration_days
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.questions import state_token
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000006006"


def family(*children, ch=CH):
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    home = store.household_for(ch, PHONE)
    for name, days in children:
        store.register_child(home, name, dob=str(date.today() - timedelta(days=days)))
    return store, conv


def answer_all(store, conv, given=None, ch=CH):
    """Answer every question "no" (or as `given`) until the result."""
    given = given or {}
    for _ in range(80):
        st = store.get_conversation(ch, PHONE)
        if st["stage"] in ("immunisation", "profile"):
            conv.handle(ch, PHONE, "yes" if st["stage"] == "immunisation" else "no")
            continue
        if st["stage"] == "harm_check":
            conv.handle(ch, PHONE, "no")
            continue
        if st["stage"] != "asking":
            return
        sign = st["pending"]
        spec = e.signs[sign]
        if sign in given:
            reply = given[sign]
        elif spec.get("unit") == "temperature":
            reply = "not sure"
        elif spec["type"] == "number":
            reply = "30" if sign == "breaths_per_minute" else "2"
        else:
            reply = "no" if spec.get("polarity", "yes") == "yes" else "yes"
        conv.handle(ch, PHONE, reply)


def emergency_alerts(store):
    return [a for a in store.alerts() if a["kind"] == "emergency"]


def test_an_emergency_typed_in_the_chat_alerts_staff(check):
    store, conv = family(("Ali", 900))
    out = conv.handle(CH, PHONE, "she is not breathing")
    check("the emergency reply", out[0].data["colour"], "pink")
    check("staff are alerted, before any check has started", len(emergency_alerts(store)), 1)
    conv.handle(CH, PHONE, "not breathing")
    check("typed again within the hour: still one alert", len(emergency_alerts(store)), 1)

    store, conv = family(("Ali", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "fever")
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    conv.handle(CH, PHONE, "he is having a fit")
    alerts = emergency_alerts(store)
    check("mid-check: alerted too", len(alerts), 1)
    check("on that check", alerts[0]["assessment_id"], aid)


def test_a_checkin_waits_for_a_check_under_way(check):
    store, conv = family(("Sana", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    first = store.get_conversation(CH, PHONE)["assessment_id"]
    k = store.checkins_for(first)[0]
    now = datetime.now(UTC)
    store.update_checkin(k["id"], due_at=now.isoformat(timespec="seconds"))

    # The family starts a new check before the check-in goes out.
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has a cough")
    busy = store.get_conversation(CH, PHONE)
    check("a question is waiting", busy["stage"], "asking")

    sent = []
    chk.run_due(store, conv, CH, lambda to, rs: sent.append(rs), now=now + timedelta(minutes=1))
    check("the check-in is not sent", sent, [])
    check("the question they are answering is kept", store.get_conversation(CH, PHONE)["pending"], busy["pending"])
    check("the check-in is still due", store.get_checkin(k["id"])["status"], "scheduled")

    # They walk away mid-check: once it counts as abandoned, the check-in goes.
    chk.run_due(store, conv, CH, lambda to, rs: sent.append(rs), now=now + timedelta(hours=7))
    check("sent later", len(sent), 1)
    left = store.db.execute("SELECT state FROM assessment WHERE id=?", (busy["assessment_id"],)).fetchone()
    check("the left check is closed, not left in progress", left["state"], "abandoned")


def test_a_refused_checkin_template_is_a_call_for_staff(check, monkeypatch):
    wa = "whatsapp"
    store, conv = family(("Sana", 900), ch=wa)
    conv.greeting(wa, PHONE)
    conv.handle(wa, PHONE, "yes")
    conv.handle(wa, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"}, ch=wa)
    aid = store.get_conversation(wa, PHONE)["assessment_id"]
    k = store.checkins_for(aid)[0]
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: False)
    # Five days on: more than 24 hours since the family wrote, so only a template may go.
    chk.run_due(
        store,
        conv,
        wa,
        lambda to, rs: True,
        now=datetime.now(UTC) + timedelta(days=5),
        template=lambda to, name: whatsapp._send_checkin_template(store, to, name),
    )
    check("not recorded as sent", store.get_checkin(k["id"])["status"], "staff_call")


def test_a_registered_child_who_has_turned_five(check):
    store, conv = family(("Omar", 5 * 366))
    conv.greeting(CH, PHONE)
    out = conv.handle(CH, PHONE, "yes")
    check("told the chatbot is for under-5s", any("children under 5" in (r.text or "") for r in out), True)
    check("no check is started", store.get_conversation(CH, PHONE), None)
    check("staff are told", [a["kind"] for a in store.alerts()], ["too_old"])


def test_no_sending_without_the_app_secret(monkeypatch):
    monkeypatch.setattr(whatsapp, "LIVE", True)
    monkeypatch.setattr(whatsapp, "APP_SECRET", "")

    def started():
        raise AssertionError("the bot started without the app secret")

    monkeypatch.setattr(whatsapp, "PlatformStore", started)
    with pytest.raises(SystemExit):
        whatsapp.main()


def to_question(store, conv, target, opening="she has a cough"):
    """Start a check and answer "no" (or normal counts) until `target` is asked."""
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, opening)
    for _ in range(60):
        st = store.get_conversation(CH, PHONE)
        if st["stage"] == "asking" and st["pending"] == target:
            return
        if st["stage"] == "harm_check":
            conv.handle(CH, PHONE, "no")
            continue
        spec = e.signs[st["pending"]]
        if st["pending"] == "cough_or_difficult_breathing":
            conv.handle(CH, PHONE, "yes")
        elif spec["type"] == "number":
            conv.handle(CH, PHONE, "2")
        else:
            conv.handle(CH, PHONE, "no" if spec.get("polarity", "yes") == "yes" else "yes")
    raise AssertionError(f"{target} was never asked")


@pytest.mark.parametrize(
    "sign, reply",
    [
        ("convulsions", "no he is having fits"),
        ("convulsions", "no he had a seizure"),
        ("unable_to_drink", "yes he cant"),
        ("vomits_everything", "no he vomits everything"),
        ("lethargic_or_unconscious", "nahi wo uth nahi raha"),
    ],
)
def test_a_mixed_answer_to_a_danger_sign_is_asked_again(check, sign, reply):
    store, conv = family(("Ali", 900))
    to_question(store, conv, sign)
    out = conv.handle(CH, PHONE, reply)
    check("asked again, not taken by its first word", store.get_conversation(CH, PHONE)["pending"], sign)
    check("with the please-tap line", "Please tap an option" in out[0].text, True)
    conv.handle(CH, PHONE, reply)
    facts = {r["name"]: r["value"] for r in store.db.execute("SELECT name, value FROM fact")}
    check("unclear twice: recorded as not sure", facts.get(sign), "null")


def test_a_clear_answer_to_a_danger_sign_still_works(check):
    store, conv = family(("Ali", 900))
    to_question(store, conv, "convulsions")
    conv.handle(CH, PHONE, "no he didnt")
    check(
        "an echo that agrees with itself is an answer",
        store.get_conversation(CH, PHONE)["pending"] != "convulsions",
        True,
    )


def test_each_checkin_question_has_its_own_button_token(check):
    store, conv = family(("Sana", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    k = store.checkins_for(aid)[0]
    store.update_checkin(k["id"], due_at=datetime.now(UTC).isoformat(timespec="seconds"))
    chk.run_due(store, conv, CH, lambda to, rs: None, now=datetime.now(UTC) + timedelta(minutes=1))
    first = state_token(store.get_conversation(CH, PHONE))
    conv.handle(CH, PHONE, "yes")  # able to drink: the next question
    second = state_token(store.get_conversation(CH, PHONE))
    check("the token changes with the question", first != second, True)


@pytest.mark.parametrize(
    "said, days",
    [
        ("21 days", 21),
        ("11 days", 11),
        ("31 days", 31),
        ("1 day", 1),
        ("3 weeks", 21),
        ("2 ہفتے", 14),
        ("۳ دن", 3),
        ("10 din se", 10),
        ("since yesterday", 1),
        ("2 months", 60),
        ("today it has been 21 days", 21),
        ("1-2 months", 60),
        ("3 or 4 days", 4),
    ],
)
def test_days_are_read_whole(said, days):
    assert parse_duration_days(said) == days


@pytest.mark.parametrize("reply", ["20 in 30 seconds", "25 in half a minute", "30 sec me 20"])
def test_a_count_over_part_of_a_minute_is_asked_again(check, reply):
    store, conv = family(("Ali", 900))
    to_question(store, conv, "breaths_per_minute")
    out = conv.handle(CH, PHONE, reply)
    check("still asking for the count", store.get_conversation(CH, PHONE)["pending"], "breaths_per_minute")
    check("with the full-minute line", any("one full minute" in (r.text or "") for r in out), True)


def test_a_message_that_fails_still_gets_a_reply(check, monkeypatch):
    store, conv = family(("Ali", 900), ch="whatsapp")
    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append((to, body)) or True)

    def broken(conv, message):
        raise RuntimeError("something broke")

    monkeypatch.setattr(whatsapp, "handle_message", broken)
    payload = {
        "entry": [
            {
                "changes": [
                    {"value": {"messages": [{"from": PHONE, "id": "wamid.X", "type": "text", "text": {"body": "hi"}}]}}
                ]
            }
        ]
    }
    import json

    whatsapp.process(router_for(conv), json.dumps(payload).encode())
    check(
        "the family is told to call, or to go to emergency (the platform's line, agreed 23 Dec 2026)",
        sent[0][1]["text"]["body"],
        whatsapp.NOT_AVAILABLE,
    )
    check("staff are asked to phone them", [a["kind"] for a in store.alerts()], ["error"])


# ---- second review -------------------------------------------------------------------------


@pytest.mark.parametrize("reply", ["0 in 30 seconds", "0 in 1 minute"])
def test_a_count_of_nought_is_an_emergency_whatever_the_timing(check, reply):
    store, conv = family(("Ali", 900))
    to_question(store, conv, "breaths_per_minute")
    out = conv.handle(CH, PHONE, reply)
    check("the emergency reply, not a recount", [r.data.get("colour") for r in out if "colour" in r.data], ["pink"])


@pytest.mark.parametrize("reply, asked_again", [("20/30s", True), ("45 in 60 seconds", False)])
def test_part_minute_and_full_minute_counts(check, reply, asked_again):
    store, conv = family(("Ali", 900))
    to_question(store, conv, "breaths_per_minute")
    conv.handle(CH, PHONE, reply)
    still = store.get_conversation(CH, PHONE)["pending"] == "breaths_per_minute"
    check("asked again only for part of a minute", still, asked_again)


def _checkin_started(store, conv):
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    k = store.checkins_for(aid)[0]
    store.update_checkin(k["id"], due_at=datetime.now(UTC).isoformat(timespec="seconds"))
    chk.run_due(store, conv, CH, lambda to, rs: None, now=datetime.now(UTC) + timedelta(minutes=1))
    return k["id"]


def test_a_mixed_answer_to_a_checkin_danger_sign_is_asked_again(check):
    store, conv = family(("Sana", 900))
    kid = _checkin_started(store, conv)
    conv.handle(CH, PHONE, "yes")  # able to drink
    conv.handle(CH, PHONE, "no")  # does not vomit everything
    out = conv.handle(CH, PHONE, "no she had a seizure")
    check("asked again, not taken as no", "fit_since_now" in store.get_checkin(kid)["answers"], False)
    check("with the please-tap line", any("Please tap an option" in (r.text or "") for r in out), True)
    out = conv.handle(CH, PHONE, "no she had a seizure")
    check("unclear twice: not sure, recorded as such", store.get_checkin(kid)["answers"]["fit_since_now"], None)
    check("which is the emergency result", [r.data.get("colour") for r in out if "colour" in r.data], ["pink"])


def test_the_checkin_round_holds_the_family_lock_from_busy_check_to_send(check, monkeypatch):
    import contextlib

    store, conv = family(("Sana", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    k = store.checkins_for(aid)[0]
    store.update_checkin(k["id"], due_at=datetime.now(UTC).isoformat(timespec="seconds"))
    held, seen = [], []

    @contextlib.contextmanager
    def lock(sender):
        held.append(sender)
        yield
        held.remove(sender)

    real_busy = chk._busy
    monkeypatch.setattr(chk, "_busy", lambda *a: seen.append(("busy", list(held))) or real_busy(*a))
    chk.run_due(store, conv, CH, lambda to, rs: seen.append(("send", list(held))), now=datetime.now(UTC), lock=lock)
    check("the busy check and the send both under the family's lock", seen, [("busy", [PHONE]), ("send", [PHONE])])


def test_a_checkin_that_could_not_be_delivered_leaves_no_question_open(check):
    store, conv = family(("Sana", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    k = store.checkins_for(aid)[0]
    store.update_checkin(k["id"], due_at=datetime.now(UTC).isoformat(timespec="seconds"))
    chk.run_due(store, conv, CH, lambda to, rs: False, now=datetime.now(UTC) + timedelta(minutes=1))
    check("a call for staff", store.get_checkin(k["id"])["status"], "staff_call")
    check("the family is not left in the check-in", store.get_conversation(CH, PHONE)["stage"], "done")


def test_an_emergency_typed_while_paused_still_alerts_staff(check):
    store, conv = family(("Ali", 900))
    store.pause_all(by="Admin", reason="other", note="maintenance")
    out = conv.handle(CH, PHONE, "she is not breathing")
    check("the emergency reply", out[0].data["colour"], "pink")
    check("staff are alerted", len(emergency_alerts(store)), 1)


def test_an_emergency_after_a_finished_check_keeps_that_check(check):
    store, conv = family(("Sana", 900))
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    conv.handle(CH, PHONE, "she has fever since 2 days")
    answer_all(store, conv, {"fever": "yes", "runny_nose": "yes"})
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    before = store.db.execute("SELECT colour FROM assessment WHERE id=?", (aid,)).fetchone()["colour"]
    findings = store.db.execute("SELECT COUNT(*) FROM finding WHERE assessment_id=?", (aid,)).fetchone()[0]
    conv.handle(CH, PHONE, "she is not breathing")
    after = store.db.execute("SELECT colour FROM assessment WHERE id=?", (aid,)).fetchone()["colour"]
    check("the finished check keeps its outcome", after, before)
    check(
        "and its findings",
        store.db.execute("SELECT COUNT(*) FROM finding WHERE assessment_id=?", (aid,)).fetchone()[0],
        findings,
    )
    check("staff are still alerted", len(emergency_alerts(store)), 1)


def test_a_child_on_their_fifth_birthday_is_not_checked(check):
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    home = store.household_for(CH, PHONE)
    today = datetime.now(UTC).date()
    try:
        born = today.replace(year=today.year - 5)
    except ValueError:
        born = today.replace(year=today.year - 5, day=28)
    store.register_child(home, "Zara", dob=born.isoformat())
    conv.greeting(CH, PHONE)
    conv.handle(CH, PHONE, "yes")
    check("staff are told", [a["kind"] for a in store.alerts()], ["too_old"])


def test_staff_are_alerted_even_if_the_could_not_answer_reply_fails(check, monkeypatch):
    import json

    store, conv = family(("Ali", 900), ch="whatsapp")

    def no_send(to, body, store=None):
        raise OSError("Meta down")

    def broken(conv, message):
        raise RuntimeError("something broke")

    monkeypatch.setattr(whatsapp, "send", no_send)
    monkeypatch.setattr(whatsapp, "handle_message", broken)
    message = {"from": PHONE, "id": "wamid.Y", "type": "text", "text": {"body": "hi"}}
    whatsapp.process(
        router_for(conv), json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()
    )
    check("staff are alerted", [a["kind"] for a in store.alerts()], ["error"])


def test_go_back_in_a_checkin_leaves_the_original_check_alone(check):
    store, conv = family(("Sana", 900))
    _checkin_started(store, conv)
    aid = store.get_conversation(CH, PHONE)["assessment_id"]
    facts = store.db.execute("SELECT COUNT(*) FROM fact WHERE assessment_id=?", (aid,)).fetchone()[0]
    out = conv.handle(CH, PHONE, "go back")
    check("told there is nothing to go back to", out[0].text, "There is no earlier answer to go back to.")
    check(
        "the original check keeps every answer",
        store.db.execute("SELECT COUNT(*) FROM fact WHERE assessment_id=?", (aid,)).fetchone()[0],
        facts,
    )
