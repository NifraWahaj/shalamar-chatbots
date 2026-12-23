"""Medicine follow-up: a doctor's prescription, reminders and the family's answers.

    uv run pytest tests/features/test_medicine.py

Only doctors from Medical Officer / PG Trainee up add or stop a course. The family is told the
medicine exactly as written, with its precautions; reminded at each dose, once a day, or both;
their answers are recorded (a missed dose is not an alert); a reaction is an emergency, an urgent
alert, and stops the reminders. Nothing goes out while the chatbot is stopped or paused.
"""

from datetime import UTC, date, datetime, timedelta, timezone

from helpers import listed

from shalamar import accounts
from shalamar_paediatrics import medicine
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}
CH, MUM = "whatsapp", "923000003001"
PKT = timezone(timedelta(hours=5))


def at(day: date, hhmm: str) -> datetime:
    """A moment in Pakistan time."""
    return datetime.combine(day, datetime.strptime(hhmm, "%H:%M").time(), PKT)


def test_medicine(check, tmp_path):

    store = SQLiteStore(tmp_path / "medicine.db")
    e = Engine()
    rules = e.rules["medicine"]
    conv = Conversation(e, store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob="2024-04-01")
    conv.greeting(CH, MUM)
    conv.handle(CH, MUM, "yes")
    conv.handle(CH, MUM, "cough")
    aid = store.get_conversation(CH, MUM)["assessment_id"]

    def person(username, roles, job=""):
        return accounts.create(
            store,
            BOSS,
            username,
            username.replace(".", " ").title(),
            roles,
            PW,
            job_title=job,
            works_in=["paediatrics"],
        )["staff"]

    pgr = person("dr.hina", ["doctor"], "medical_officer")
    nurse, desk = person("dr.hod", ["viewer"], "hod"), person("front.desk", ["front_desk"], "registration_officer")
    team = person("it.officer", ["system_admin"], "it_officer")

    today = datetime.now(PKT).date()
    tomorrow = today + timedelta(days=1)
    form = {
        "medicine": "Amoxicillin syrup",
        "strength": "250 mg / 5 ml",
        "dose": "5 ml",
        "per_day": 2,
        "times": ["08:00", "20:00"],
        "food": "after",
        "days": 3,
        "start_date": tomorrow.isoformat(),
        "reminder": "both",
        "prescribed_by": "Dr. Khan (SR)",
    }

    # Who may prescribe
    check(
        "Viewers, the front desk and system administrators cannot add one",
        [medicine.can_prescribe(u) for u in (nurse, desk, team)],
        [False, False, False],
    )
    check("and are refused if they try", "error" in medicine.start(store, e, nurse, aid, form), True)
    check("a doctor can", medicine.can_prescribe(pgr), True)

    # What the doctor must fill in correctly
    bad = {
        "two times for twice a day": {**form, "times": ["08:00"]},
        "times in order": {**form, "times": ["20:00", "08:00"]},
        "a real time": {**form, "times": ["08:00", "25:00"]},
        "at most 30 days": {**form, "days": 31},
        "not in the past": {**form, "start_date": (today - timedelta(days=1)).isoformat()},
        "a reminder type": {**form, "reminder": "weekly"},
        "a dose": {**form, "dose": " "},
        "a medicine": {**form, "medicine": ""},
        "at most 6 times a day": {
            **form,
            "per_day": 7,
            "times": ["02:00", "06:00", "10:00", "13:00", "16:00", "19:00", "22:00"],
        },
        "before or after food only": {**form, "food": "with milk"},
    }
    check(
        "each wrong entry is refused, with a reason",
        {k: "error" in medicine.start(store, e, pgr, aid, f) for k, f in bad.items()},
        dict.fromkeys(bad, True),
    )

    # A check-in already waiting for this case, due before the course ends
    child_id = store.get_conversation(CH, MUM)["child_id"]
    soon = (datetime.now(UTC) + timedelta(hours=2)).isoformat(timespec="seconds")
    cid = store.add_checkin(aid, CH, MUM, child_id, soon, e.rules["checkins"]["default"]["questions"])

    home = store.household_for("phone", MUM)
    store.hold(home, by="Nurse")
    check(
        "not while the chatbot is stopped for the family (reminders would not go out)",
        "error" in medicine.start(store, e, pgr, aid, form),
        True,
    )
    store.release(home)
    store.pause_all(by="Admin", reason="maintenance")
    check("nor while it is paused for everyone", "error" in medicine.start(store, e, pgr, aid, form), True)
    store.resume_all()
    check(
        "nothing was created or sent by those attempts",
        (medicine.view(store, e, pgr, aid)["courses"], store.take_outbox(CH, MUM)),
        ([], []),
    )

    out = medicine.start(store, e, pgr, aid, form)
    course = out["courses"][0]
    check(
        "a doctor starts it: prescribed by and entered by are kept",
        (course["prescribed_by"], course["entered_by"], course["status"]),
        ("Dr. Khan (SR)", "Dr Hina (MO)", "active"),
    )
    told = store.take_outbox(CH, MUM)
    text = told[0]["text"] if told else ""
    check(
        "the family is told the medicine exactly as the doctor wrote it",
        "Amoxicillin syrup 250 mg / 5 ml: 5 ml, 2 times a day, after food" in text,
        True,
    )
    check(
        "with when, how they will be reminded, and every precaution",
        (
            "For 3 days," in text,
            "8:00 am, 8:00 pm" in text,
            all(p.format(name="Ali")[:40] in text for p in rules["precautions"]),
        ),
        (True, True, True),
    )
    check("never two doses together is among them", "Never give two doses together." in text, True)
    prompts = store.medicine_prompts(course["id"])
    check(
        "3 days, 2 doses a day and a daily check: 9 messages planned",
        (len(prompts), sorted({p["kind"] for p in prompts})),
        (9, ["daily", "dose"]),
    )
    moved = store.db.execute("SELECT due_at, note FROM checkin WHERE id=?", (cid,)).fetchone()
    check(
        "the check-in waits for the end of the course, so the family is not asked twice",
        (moved["due_at"] > max(p["due_at"] for p in prompts), moved["note"]),
        (True, "moved to the end of the medicine course"),
    )
    store.update_checkin(cid, status="cancelled", note="test")

    sent = []

    def deliver(to, replies):
        return sent.append((to, replies))

    check("nothing is sent before its time", medicine.run_due(store, conv, CH, deliver, now=at(tomorrow, "07:59")), [])
    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow, "08:01"))
    q = sent[-1][1][0] if sent else None
    check(
        "at 8:00 the dose reminder goes to the family, with Given / Missed / Stop reminders",
        (sent[-1][0] if sent else None, [o["label"] for o in q.data["options"]] if q else None),
        (MUM, ["Given", "Missed", "Stop reminders"]),
    )
    check(
        "it names the medicine and asks about the dose",
        ("Amoxicillin syrup" in q.text, "Have you given this dose?" in q.text),
        (True, True),
    )
    state_before = store.get_conversation(CH, MUM)
    reply = conv.handle(CH, MUM, q.data["options"][0]["id"])
    check("tapping Given: noted", [x.text for x in reply], ["Noted."])
    check(
        "the family's own check is not disturbed",
        (store.get_conversation(CH, MUM)["pending"], store.get_conversation(CH, MUM)["stage"]),
        (state_before["pending"], state_before["stage"]),
    )
    check(
        "tapping it again: already recorded",
        [x.text for x in conv.handle(CH, MUM, q.data["options"][0]["id"])],
        [rules["already"]],
    )

    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow, "20:00"))
    reply = conv.handle(CH, MUM, "Missed")
    check(
        "typing Missed answers the evening dose: the missed-dose precaution",
        [x.text for x in reply],
        [rules["missed"]],
    )
    check("a missed dose is not an alert", [a for a in store.alerts() if a["kind"].startswith("medicine")], [])

    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow, "21:00"))
    q = sent[-1][1][0]
    check(
        "an hour after the last dose, the daily check",
        (q.text.startswith("Medicine check for Ali, day 1 of 3"), [o["label"] for o in q.data["options"]]),
        (True, ["All doses given", "Missed some", "Stopped giving"]),
    )
    reply = conv.handle(CH, MUM, "Missed some")
    check(
        "then the side-effect question",
        (reply[0].text, reply[1].text, [o["label"] for o in reply[1].data["options"]]),
        (rules["some"], rules["side"].format(name="Ali"), ["Yes, a reaction", "No reaction", "Stop reminders"]),
    )
    # Typed rather than tapped, as a parent often does (found on a phone test).
    check("a typed 'nahi': no reaction, noted", [x.text for x in conv.handle(CH, MUM, "nahi")], ["Noted."])

    view = medicine.view(store, e, nurse, aid)["courses"][0]
    check("staff see what the family answered", (view["given"], view["missed"], view["daily_some"]), (1, 1, 1))

    # Stopped for the family, or paused for everyone: nothing goes out; late ones are not sent later
    store.hold(store.household_for("phone", MUM), by="Nurse")
    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow + timedelta(days=1), "08:00"))
    store.release(store.household_for("phone", MUM))
    skipped = [p for p in store.medicine_prompts(course["id"]) if p["status"] == "skipped"]
    check(
        "while staff have stopped the chatbot, the reminder is not sent",
        [p["note"] for p in skipped],
        ["chatbot stopped by staff"],
    )
    store.pause_all(by="Admin", reason="maintenance")
    check(
        "while paused for everyone, nothing goes out",
        medicine.run_due(store, conv, CH, deliver, now=at(tomorrow + timedelta(days=1), "20:00")),
        [],
    )
    store.resume_all()
    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow + timedelta(days=1), "23:30"))
    late = [p["note"] for p in store.medicine_prompts(course["id"]) if p["status"] == "skipped"]
    check(
        "reminders more than 2 hours late (the 20:00 dose, the 21:00 check) are not sent at all",
        late.count("not sent in time"),
        2,
    )

    # Only a doctor stops it; the family is told
    check("a nurse cannot stop it", "error" in medicine.stop(store, e, nurse, course["id"]), True)
    store.take_outbox(CH, MUM)
    out = medicine.stop(store, e, pgr, course["id"])
    check(
        "the doctor stops it; the family is told; nothing more is planned",
        (
            out["courses"][0]["status"],
            [m["text"].split("\n")[0] for m in store.take_outbox(CH, MUM)],
            any(p["status"] == "scheduled" for p in store.medicine_prompts(course["id"])),
        ),
        ("stopped", ["The doctor has stopped the reminders for Ali's medicine:"], False),
    )

    # Dose reminders only, once a day: the side-effect question follows the day's dose; a reaction
    once = {
        **form,
        "medicine": "Zinc tablet",
        "strength": "20 mg",
        "dose": "1 tablet",
        "per_day": 1,
        "times": ["09:00"],
        "food": "",
        "days": 2,
        "reminder": "dose",
        "prescribed_by": "",
    }
    out = medicine.start(store, e, pgr, aid, once)
    zinc = next(c for c in out["courses"] if c["medicine"] == "Zinc tablet")
    check("the prescriber is the doctor entering it when left blank", zinc["prescribed_by"], "Dr Hina (MO)")
    check(
        "two medicines on one case, each with its own times",
        [c["times"] for c in medicine.view(store, e, pgr, aid)["courses"]],
        [["08:00", "20:00"], ["09:00"]],
    )
    medicine.run_due(store, conv, CH, deliver, now=at(tomorrow, "09:00"))
    reply = conv.handle(CH, MUM, "Given")
    check(
        "dose reminders only: after the day's dose, the side-effect question",
        [x.text for x in reply],
        ["Noted.", rules["side"].format(name="Ali")],
    )
    reply = conv.handle(CH, MUM, "Yes, a reaction")
    check(
        "a reaction: stop it and come to emergency",
        (reply[0].text, reply[0].data.get("emergency")),
        (rules["reaction"].format(name="Ali"), True),
    )
    zinc_now = store.medicine_course(zinc["id"])
    check(
        "and the reminders stop at once",
        (
            zinc_now["status"],
            zinc_now["stopped_by"],
            any(p["status"] == "scheduled" for p in store.medicine_prompts(zinc["id"])),
        ),
        ("stopped", "reaction reported by the family", False),
    )
    alert = [a for a in store.alerts() if a["kind"] == "medicine_reaction"]
    check("staff get an urgent alert", (len(alert), alert[0]["level"] if alert else None), (1, "bad"))

    check("with nothing waiting, a typed Given is an ordinary message", medicine.answer(conv, CH, MUM, "Given"), None)
    check(
        "another number cannot answer this family's reminder",
        medicine.answer(conv, CH, "923000003999", f"med:given:{prompts[0]['id']}"),
        None,
    )
    acts = [row[0] for row in store.db.execute("SELECT action FROM audit WHERE action LIKE 'medicine_%' ORDER BY id")]
    check(
        "all of it is in the Audit Log",
        (acts[0], acts.count("medicine_answer"), "medicine_stopped" in acts, "medicine_reaction" in acts),
        ("medicine_started", 6, True, True),
    )
    check(
        "the case's messages include the reminders and answers",
        any("Medicine time for Ali" in m["text"] for m in store.messages(aid)),
        True,
    )
    check("staff still see the chatbot's result unchanged", listed(store)[0]["ref"], aid)


def test_a_reminder_that_could_not_be_sent_is_not_recorded_as_sent(check, tmp_path):
    """When WhatsApp cannot be reached (for example after a loss of internet), the sender
    alerts staff and returns False; the reminder is then recorded as failed, not sent."""
    store = SQLiteStore(tmp_path / "failed.db")
    e = Engine()
    conv = Conversation(e, store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob="2024-04-01")
    conv.greeting(CH, MUM)
    conv.handle(CH, MUM, "yes")
    conv.handle(CH, MUM, "cough")
    aid = store.get_conversation(CH, MUM)["assessment_id"]
    doctor = accounts.create(
        store, BOSS, "dr.hina", "Dr Hina", ["doctor"], PW, job_title="medical_officer", works_in=["paediatrics"]
    )["staff"]
    tomorrow = datetime.now(PKT).date() + timedelta(days=1)
    form = {
        "medicine": "Amoxicillin syrup",
        "strength": "",
        "dose": "5 ml",
        "per_day": 1,
        "times": ["08:00"],
        "food": "",
        "days": 1,
        "start_date": tomorrow.isoformat(),
        "reminder": "both",
        "prescribed_by": "",
    }
    out = medicine.start(store, e, doctor, aid, form)
    assert out.get("ok"), out
    course = store.medicine_courses(aid)[0]
    medicine.run_due(store, conv, CH, lambda to, replies: False, now=at(tomorrow, "08:01"))
    dose = next(p for p in store.medicine_prompts(course["id"]) if p["kind"] == "dose")
    check("recorded as failed, not sent", (dose["status"], dose["sent_at"]), ("failed", None))


def test_the_family_can_stop_the_reminders(check, tmp_path):
    """A parent can stop the reminders, as a doctor can: "Stop reminders" on a reminder, asked
    once more, then "Yes, stop". The case shows it was the family; the medicine is not stopped."""
    store = SQLiteStore(tmp_path / "stop.db")
    e = Engine()
    rules = e.rules["medicine"]
    conv = Conversation(e, store, require_enrolment=False)
    store.register_child(store.household_for("phone", MUM), "Ali", dob="2024-04-01")
    conv.greeting(CH, MUM)
    conv.handle(CH, MUM, "yes")
    conv.handle(CH, MUM, "cough")
    aid = store.get_conversation(CH, MUM)["assessment_id"]
    doctor = accounts.create(
        store, BOSS, "dr.hina", "Dr Hina", ["doctor"], PW, job_title="medical_officer", works_in=["paediatrics"]
    )["staff"]
    tomorrow = datetime.now(PKT).date() + timedelta(days=1)
    form = {
        "medicine": "Amoxicillin syrup",
        "strength": "",
        "dose": "5 ml",
        "per_day": 2,
        "times": ["08:00", "20:00"],
        "food": "",
        "days": 3,
        "start_date": tomorrow.isoformat(),
        "reminder": "both",
        "prescribed_by": "",
    }
    assert medicine.start(store, e, doctor, aid, form).get("ok")
    course = store.medicine_courses(aid)[0]
    sent = []
    medicine.run_due(store, conv, CH, lambda to, rs: sent.append(rs), now=at(tomorrow, "08:01"))
    stop = next(o for o in sent[-1][0].data["options"] if o["label"] == "Stop reminders")

    ask = conv.handle(CH, MUM, stop["id"])
    check(
        "a tap on Stop reminders asks once more", ask[0].text.startswith("Stop the reminders for Ali's medicine?"), True
    )
    check(
        "with Yes, stop and Keep reminders",
        [o["label"] for o in ask[0].data["options"]],
        ["Yes, stop", "Keep reminders"],
    )
    check("nothing stopped yet", store.medicine_course(course["id"])["status"], "active")

    kept = conv.handle(CH, MUM, next(o["id"] for o in ask[0].data["options"] if o["label"] == "Keep reminders"))
    check(
        "Keep reminders: they carry on",
        ([x.text for x in kept], store.medicine_course(course["id"])["status"]),
        ([rules["stop_kept"]], "active"),
    )

    medicine.run_due(store, conv, CH, lambda to, rs: sent.append(rs), now=at(tomorrow, "20:01"))
    conv.handle(CH, MUM, "Stop reminders")  # typed, as well as tapped
    done = conv.handle(CH, MUM, "Yes, stop")
    c = store.medicine_course(course["id"])
    check("Yes, stop: the reminders end", (c["status"], c["stopped_by"]), ("stopped", "the family"))
    check("the family is told to keep giving the medicine", [x.text for x in done], [rules["stop_done"].format(days=3)])
    check(
        "nothing more is sent",
        [p["status"] for p in store.medicine_prompts(course["id"]) if p["status"] == "scheduled"],
        [],
    )
    check("no alert for staff: they see it on the case", [a for a in store.alerts() if "medicine" in a["kind"]], [])
    check(
        "it is in the audit log", any(r["action"] == "medicine_stopped_by_family" for r in store.recent_audit()), True
    )


def test_the_medicine_line_stays_whole_in_urdu(check):
    """The doctor's own line has a colon and numbers in it; the numbers before it take none of it."""
    from shalamar import urdu

    line = "Amoxicillin syrup 250 mg / 5 ml: 5 ml, 3 times a day"
    daily = urdu.say(f"Medicine check for Ali, day 2 of 5:\n{line}\nHas Ali had all of today's doses?", "ur")
    dose = urdu.say(f"Medicine time for Ali (08:00):\n{line}\nHave you given this dose?", "ur")
    check(
        "the daily check", (daily.split("\n")[0], daily.split("\n")[1]), ("Ali کی دوا کی جانچ، 5 دن میں سے دن 2:", line)
    )
    check("the reminder", (dose.split("\n")[0], dose.split("\n")[1]), ("Ali کی دوا کا وقت (08:00):", line))
