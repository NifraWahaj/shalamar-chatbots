"""Medicine reminders of any chatbot (src/shalamar/medicine.py): a doctor adds a medicine on its case
page, the platform sends the reminders in that chatbot's own words, and records the answers.

    uv run pytest tests/features/test_medicine_reminders.py
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE

from shalamar import accounts, audit_log, numbers, plug, web, whatsapp
from shalamar.plug import Reminders, description_problem

PASSWORD = "a-long-test-password"
PKT = timezone(timedelta(hours=5))
# A made-up chatbot's words, nothing like a real one's: nobody should give anyone this advice.
WORDS = Reminders(
    started="Medicine for {name}: {medicine}, {days} days, {start} to {end}, from {doctor}.",
    how={"dose": "At {times}.", "daily": "Once a day.", "both": "At {times}, and once a day."},
    remember_heading="Remember:",
    remember=("Ask before you take a missed dose.",),
    dose="{time}: {medicine}. Taken?",
    dose_buttons={"given": "Taken", "missed": "Not taken", "stop": "No more messages"},
    daily="Day {day} of {days}: all taken?",
    daily_buttons={"all": "All taken", "some": "Not all", "stopped": "I stopped"},
    side="Did {name} feel shaky?",
    side_buttons={"reacted": "Shaky", "not_reacted": "Fine", "stop": "No more messages"},
    stop_question="No more messages about {medicine}?",
    stop_buttons={"confirm": "No more", "keep": "Carry on"},
    replies={
        "given": "Good.",
        "missed": "Phone the clinic about the missed dose.",
        "all": "Well done.",
        "some": "Phone the clinic.",
        "stopped": "Phone the clinic today.",
        "reacted": "Eat something sweet now.",
        "not_reacted": "Good to hear.",
        "confirm": "No more messages.",
        "keep": "We carry on.",
    },
    already="We have that.",
    stopped_by_doctor="The doctor ended these.",
    reaction_signs="Felt shaky",
    reaction_told="told to eat something sweet",
    food={"before": "before eating", "after": "after eating"},
    times={1: ("09:00",), 2: ("09:00", "21:00")},
    max_days=10,
)
REMINDS = replace(SAMPLE, reminders=WORDS)
CASE = "/api/v2/cases/S-0001/medicine"
FIRST = date(2026, 12, 23)  # the day after the phone's clock


def _at(day: int, hhmm: str) -> datetime:
    return datetime.combine(FIRST + timedelta(days=day - 1), datetime.strptime(hhmm, "%H:%M").time(), PKT)


def _course(**more) -> dict:
    return {"medicine": "Metformin", "strength": "500 mg", "dose": "1 tablet", "per_day": 1, "times": ["09:00"],
            "food": "after", "days": 2, "start_date": FIRST.isoformat(), "reminder": "dose", **more}  # fmt: skip


class Clinic:
    """The staff pages and a family's phone, with a chatbot that has reminders beside one that has none."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.phone = Phone(tmp_path, monkeypatch, (REMINDS, OTHER))
        (tmp_path / "dist" / "assets").mkdir(parents=True)
        self.app = web.create_app(self.phone.store, chatbots=self.phone.loaded, frontend_dist=tmp_path / "dist")
        monkeypatch.setattr("shalamar.medicine._now", lambda: self.phone.clock)
        self.phone.ready({"sample", "other"})
        self.bot = self.phone.bots["sample"]
        self.bot.seen[PHONE] = ["a sore arm"]
        self.doctor = self.signed_in("dr.sample", ["sample"])
        self.doctor.get("/api/v2/cases")

    def signed_in(self, username: str, works: list[str], role: str = "doctor") -> TestClient:
        boss = {"id": "x", "username": "boss", "name": "Boss"}
        accounts.create(self.phone.store, boss, username, username, [role], PASSWORD, job_title="medical_officer",
                        works_in=works)  # fmt: skip
        c = TestClient(self.app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    def add(self, **more) -> dict:
        res = self.doctor.post(CASE, json={"course": _course(**more)})
        assert res.status_code == 201, res.text
        return res.json()["courses"][-1]

    def round(self, at: datetime) -> list[dict]:
        """The platform's round at this time: what the family is sent."""
        self.phone.clock, before = at, len(self.phone.got)
        self.phone.router.run_reminders("sample")
        return self.phone.got[before:]

    def told(self) -> list[str]:
        return [m["text"] for m in self.phone.store.take_outbox("whatsapp")]


@pytest.fixture
def clinic(tmp_path, monkeypatch):
    c = Clinic(tmp_path, monkeypatch)
    yield c
    c.phone.store.close()


def test_a_course_from_start_to_end(check, clinic):
    phone, store = clinic.phone, clinic.phone.store
    told: list[tuple[str, datetime]] = []
    clinic.bot.medicine_started = lambda ref, until: bool(told.append((ref, until))) or True
    page = clinic.doctor.get("/api/v2/cases/S-0001").json()
    form = clinic.doctor.get(CASE).json()
    check("its case page offers them, with its own limits",
          (page["reminders"], form["can_prescribe"], form["max_days"], form["max_per_day"], form["default_times"]),
          (True, True, 10, 2, {"1": ["09:00"], "2": ["09:00", "21:00"]}))  # fmt: skip
    clinic.add()
    check("the family is told, in the chatbot's words", clinic.told(),
          ["Medicine for Zara Testname: Metformin 500 mg: 1 tablet, once a day, after eating, 2 days, 23 Dec to 24 Dec, "
           "from dr.sample (MO).\n\nAt 9:00 am.\n\nRemember:\n- Ask before you take a missed dose."])  # fmt: skip
    check("its chatbot is told when they end", told, [("c-7901", _at(2, "09:00").astimezone(UTC))])
    check("nothing before its time", clinic.round(_at(1, "08:59")), [])
    clinic.round(_at(1, "09:01"))
    check("the reminder, with its buttons", (phone.got[-1]["interactive"]["body"]["text"],
          [b["reply"]["title"] for b in phone.got[-1]["interactive"]["action"]["buttons"]]),
          ("9:00 am: Metformin 500 mg: 1 tablet, once a day, after eating. Taken?",
           ["Taken", "Not taken", "No more messages"]))  # fmt: skip
    heard = list(clinic.bot.seen[PHONE])
    check("not taken: its own words, then its question about a reaction", phone.say("", tap=phone.buttons()[1]),
          ["Phone the clinic about the missed dose.\n\nDid Zara Testname feel shaky?"])  # fmt: skip
    check("a reaction", phone.say("Shaky"), ["Eat something sweet now."])
    check("its chatbot is given none of it", clinic.bot.seen[PHONE], heard)
    (alert,) = [a for a in store.alerts() if a["kind"] == "medicine_reaction"]
    check("staff of that programme are alerted at once",
          (alert["level"], alert["programme"], alert["case_ref"], alert["title"], alert["detail"]),
          ("bad", "sample", "S-0001", "Reaction to a medicine reported: Zara Testname",
           "Metformin 500 mg: 1 tablet, once a day, after eating. Felt shaky. Family told to eat something sweet; reminders stopped."))  # fmt: skip
    (course,) = clinic.doctor.get(CASE).json()["courses"]
    check("the case shows it", (course["status"], course["missed"], course["reaction"]), ("stopped", 1, 1))
    check("and no more are sent", clinic.round(_at(2, "09:01")), [])
    log = [m["text"] for m in clinic.doctor.get("/api/v2/cases/S-0001").json()["conversation"]]
    check("the conversation has them, a tap in the words on its button", log[-4:],
          ["Not taken", "Phone the clinic about the missed dose.", "Did Zara Testname feel shaky?", "Shaky"]
          if log[-1] == "Shaky" else ["Phone the clinic about the missed dose.", "Did Zara Testname feel shaky?",
                                      "Shaky", "Eat something sweet now."])  # fmt: skip
    entries = audit_log.rows(store, plug.Calls(phone.loaded))
    check("each is in the Audit Log, by case number",
          [e["detail"] for e in entries if e["action"] in ("medicine_answer", "medicine_reaction")],
          ["Case S-0001 (Sample): Metformin: reminders stopped",
           "Case S-0001 (Sample): Metformin day 1 side: Shaky",
           "Case S-0001 (Sample): Metformin day 1 dose: Not taken"])  # fmt: skip


def test_who_may_and_for_which_chatbots(check, clinic):
    desk, other = clinic.signed_in("desk", ["sample"], "registration_officer"), clinic.signed_in("dr.other", ["other"])
    viewer = clinic.signed_in("viewer", ["sample"], "viewer")
    sent = {"course": _course()}
    check("only one who may prescribe, in that programme",
          [c.post(CASE, json=sent).status_code for c in (desk, viewer, other)], [403, 403, 404])  # fmt: skip
    check("others may read what was added", viewer.get(CASE).json()["can_prescribe"], False)
    clinic.phone.bots["other"].seen[PHONE] = ["hello"]
    other.get("/api/v2/cases")
    theirs = other.get("/api/v2/cases/O-0001").json()
    check("a chatbot that declares none has no form",
          (theirs["reminders"], other.get("/api/v2/cases/O-0001/medicine").status_code,
           other.post("/api/v2/cases/O-0001/medicine", json=sent).status_code), (False, 404, 404))  # fmt: skip
    course = clinic.add()
    stop = f"{CASE}/{course['id']}/stop"
    check("nor may another programme's staff stop one", other.post(stop, json={}).status_code, 404)
    clinic.told()
    check("a doctor of its own stops it",
          (clinic.doctor.post(stop, json={}).json()["courses"][0]["status"], clinic.told()),
          ("stopped", ["The doctor ended these."]))  # fmt: skip
    check("once", clinic.doctor.post(stop, json={}).status_code, 400)
    for wrong in ({"per_day": 3, "times": ["09:00", "12:00", "18:00"]}, {"days": 11}, {"times": []}):
        check(f"over its limits: {wrong}", clinic.doctor.post(CASE, json={"course": _course(**wrong)}).status_code, 400)


def test_nothing_while_stopped_or_paused(check, clinic):
    store, home = clinic.phone.store, clinic.phone.store.family_of("whatsapp", PHONE)
    clinic.add(days=6)
    held = {
        "stopped for the family": (lambda: store.hold(home, "sample", by="Dr A"), lambda: store.release(home, "sample")),
        "paused for every family": (lambda: store.pause(by="Dr A", reason="test"), store.end_pause),
    }  # fmt: skip
    for day, (what, (hold, release)) in enumerate(held.items(), 1):
        hold()
        check(f"not while {what}", clinic.round(_at(day, "09:01")), [])
        release()
        check("nor late, once they are back", clinic.round(_at(day, "13:00")), [])
    check("then as before", len(clinic.round(_at(4, "09:01"))), 1)
    store.hold(home, "sample", by="Dr A")
    check("an answer while stopped goes to staff, as any message does", clinic.phone.say("Taken"),
          [SAMPLE.stopped_line])  # fmt: skip
    check("a new course is refused then", clinic.doctor.post(CASE, json={"course": _course()}).status_code, 400)
    store.release(home, "sample")
    lead = clinic.signed_in("lead", ["sample"], "programme_lead")
    check("withdrawn", lead.post("/api/v2/cases/S-0001/withdraw", json={}).status_code, 200)
    waiting = store.reminder_messages(clinic.doctor.get(CASE).json()["courses"][0]["id"])
    check("withdrawn from the study: the rest are cancelled",
          {m["note"] for m in waiting if m["due_at"] > store.reminder_messages(waiting[0]["course_id"])[3]["due_at"]},
          {"withdrawn from the study"})  # fmt: skip
    clinic.phone.clock = _at(1, "08:00") - timedelta(days=1)
    res = clinic.doctor.post(CASE, json={"course": _course()})
    check("and none can be added", (res.status_code, "withdrawn" in res.json()["error"]), (400, True))


def test_during_a_doctors_chat(check, clinic):
    phone, store = clinic.phone, clinic.phone.store
    clinic.add()
    store.set_doctor("whatsapp", PHONE, "Dr A", "2099-01-01T00:00:00+00:00")
    check("the dose is still asked about", len(clinic.round(_at(1, "09:01"))), 1)
    taken = phone.buttons()[0]
    check("a word typed is for the doctor", "How is she" in str(phone.say("Taken")), False)
    phone.say("Taken", tap=taken)
    check("a tap on the reminder is its answer", clinic.doctor.get(CASE).json()["courses"][0]["given"], 1)
    shaky, _fine, _ = phone.buttons()
    alerts = lambda: [a["title"] for a in store.alerts() if a["kind"] == "medicine_reaction"]  # noqa: E731
    phone.say("Shaky")
    check("the same word, typed to the doctor, is the doctor's", alerts(), [])
    check("the tap that reports one is answered at once", phone.say("Shaky", tap=shaky), ["Eat something sweet now."])
    check("with the urgent alert", alerts(), ["Reaction to a medicine reported: Zara Testname"])
    check("and its reminders stop", clinic.doctor.get(CASE).json()["courses"][0]["status"], "stopped")


def test_a_chatbot_that_fails_still_has_its_reminders_sent(check, clinic):
    clinic.add()

    def broken(*_):
        raise RuntimeError("broke")

    clinic.bot.case = clinic.bot.handle = clinic.bot.due = clinic.bot.yes_or_no = broken
    check("sent, with the name as it was", len(clinic.round(_at(1, "09:01"))), 1)
    check("and answered", clinic.phone.say("Taken")[0], "Good.\n\nDid Zara Testname feel shaky?")
    clinic.phone.router.stopping.set()  # each ends before its first round
    names = {t.name for t in clinic.phone.router.run_rounds()}
    check("its reminders are on a thread of their own", names, {"due-sample", "reminders-sample"})


def test_typed_answers_and_everything_else_typed(check, clinic):
    phone = clinic.phone
    clinic.add(reminder="both")
    phone.store.save_route(PHONE, bot="sample", menu_open=False, finished=True, at=phone.clock.isoformat())
    clinic.round(_at(1, "09:01"))
    check("a yes means nothing to a chatbot that does not read it: it hears it itself", phone.say("yes"),
          ["Sample heard: yes"])  # fmt: skip
    clinic.bot.yes_or_no = lambda text: {"yes": True, "no": False}.get(text)
    phone.store.save_route(PHONE, bot="sample", menu_open=False, finished=True, at=phone.clock.isoformat())
    clinic.round(_at(1, "10:01"))
    check("read by the chatbot, to the reminder just sent", phone.say("no"),
          ["Phone the clinic.\n\nDid Zara Testname feel shaky?"])  # fmt: skip
    check("the menu still opens with a reminder unanswered", "help" in phone.say("menu")[0], True)
    check("words that answer nothing go to the chatbot that reminded them, not to the menu",
          phone.say("she has a rash"), ["Sample heard: she has a rash"])  # fmt: skip


def test_the_family_stops_them(check, clinic):
    phone = clinic.phone
    course = clinic.add()
    clinic.round(_at(1, "09:01"))
    check("asked once more", phone.say("No more messages"),
          ["No more messages about Metformin 500 mg: 1 tablet, once a day, after eating?"])  # fmt: skip
    ask = phone.buttons()
    check("carry on", phone.say("", tap=ask[1]), ["We carry on."])
    check("tapped again", phone.say("", tap=ask[0]), ["We have that."])
    clinic.round(_at(2, "09:01"))
    phone.say("No more messages")
    check("no more", phone.say("No more"), ["No more messages."])
    row = phone.store.reminder_course(course["id"])
    check("the case says who", (row["status"], row["stopped_by"]), ("stopped", "the family"))
    check("no alert: staff see it on the case", [a["kind"] for a in phone.store.alerts()], [])


def test_a_corrected_number_and_a_removed_family(check, clinic):
    store = clinic.phone.store
    course = clinic.add()
    by = {"username": "boss"}
    check("the reminders follow a corrected number",
          (numbers.change_number(store, by, PHONE, "923000007902")["ok"],
           store.reminder_course(course["id"])["sender_id"]), (True, "923000007902"))  # fmt: skip
    numbers.remove_family(store, by, "923000007902")
    left = (store.reminder_course(course["id"]), store.reminder_messages(course["id"]))
    check("and go with a removed family", left, (None, []))


def test_words_that_cannot_be_used_leave_the_chatbot_out(check):
    def problem(**more) -> str:
        return description_problem(replace(SAMPLE, reminders=replace(WORDS, **more))) or ""

    check("the made-up ones are fine", problem(), "")
    wrong = {
        "nothing on a missed dose": ({"replies": {**WORDS.replies, "missed": ""}}, "replies missed is empty"),
        "a button left out": ({"dose_buttons": {"given": "Yes", "missed": "No"}}, "dose_buttons needs exactly"),
        "a button too long": ({"stop_buttons": {"confirm": "x" * 21, "keep": "No"}}, "longer than WhatsApp's 20"),
        "a question too long": ({"side": "x" * 1025}, "side is longer than WhatsApp's 1024"),
        "a blank nobody fills": ({"started": "For {patient}"}, "cannot fill"),
        "a time only a dose has": ({"daily": "At {time}?"}, "cannot fill"),
        "a gap in the times": ({"times": {1: ("09:00",), 3: ("08:00", "12:00", "18:00")}}, "times needs"),
        "times out of order": ({"times": {1: ("09:00",), 2: ("21:00", "09:00")}}, "in order"),
        "no days": ({"max_days": 0}, "max_days"),
    }
    for what, (more, said) in wrong.items():
        check(what, said in problem(**more), True)


def _report(message_id: str, **more) -> dict:
    """Meta's report that a message did not arrive, as it reaches the webhook."""
    status = {"id": message_id, "status": "failed", "recipient_id": PHONE, "errors": [{"code": 131026}], **more}
    return {"entry": [{"changes": [{"value": {"statuses": [status]}}]}]}


def test_a_reminder_whatsapp_reports_later_as_failed(check, clinic):
    phone, store = clinic.phone, clinic.phone.store
    clinic.add()
    clinic.round(_at(1, "09:01"))
    (reminder,) = [m for m in store.reminder_messages(clinic.doctor.get(CASE).json()["courses"][0]["id"])
                   if m["status"] == "sent"]  # fmt: skip
    about = phone.got[-1]["biz_opaque_callback_data"]
    check("the reminder goes with its id", about, reminder["id"])

    def alerts():
        return [(a["programme"], a["level"], a["detail"]) for a in store.alerts() if a["kind"] == "send_failed"]

    def report(payload):
        whatsapp.process(phone.router, json.dumps(payload).encode())

    report(_report("m1", status="delivered", biz_opaque_callback_data=about))
    check("one that arrived says nothing", (alerts(), store.reminder_message(about)["status"]), ([], "sent"))
    report(_report("m1", biz_opaque_callback_data=about))
    told = [("sample", "bad", "...7901: medicine reminder not delivered (WhatsApp error 131026). Phone the family.")]
    check("staff of its programme are alerted", alerts(), told)
    check("and it is no longer shown as sent", store.reminder_message(about)["status"], "failed")
    before = len(store.audit_between(None, None, 50))
    report(_report("m1", biz_opaque_callback_data=about))
    check("the same report again changes nothing", (alerts(), len(store.audit_between(None, None, 50))), (told, before))


def test_any_other_message_whatsapp_reports_later_as_failed(check, clinic):
    store = clinic.phone.store
    whatsapp.process(clinic.phone.router, json.dumps(_report("m2", errors=[])).encode())
    check("staff of every programme of the number are alerted",
          sorted((a["programme"], a["detail"]) for a in store.alerts() if a["kind"] == "send_failed"),
          [(p, "...7901: not delivered (WhatsApp error unknown). Phone the family.") for p in ("other", "sample")])  # fmt: skip
    store.db.execute("DELETE FROM alert")
    late = _report("m3", errors=[{"code": 131047}])
    whatsapp.process(clinic.phone.router, json.dumps(late).encode())
    check("one sent too long after the family last wrote says so", {a["detail"] for a in store.alerts()},
          {"...7901: not delivered (over 24 hours since their last message). Phone the family."})  # fmt: skip
    check("and System status counts it", store.audit_between(None, None, 1)[0]["action"], "send_failed")
