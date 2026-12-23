"""
Medicine follow-up.

After the child is seen, a doctor (Medical Officer or PG Trainee and above; not House
Officers, not nurses) adds each medicine they prescribed on the child's case: its name,
strength, dose, how many times a day and at what times, before or after food, for how many
days, from when, and how to remind the family:

    dose    a reminder at each dose time: "Have you given this dose?"  Given / Missed
    daily   one check a day: "Has the child had all of today's doses?"  All / Missed some / Stopped
    both    both of these

The family is told the medicine exactly as the doctor wrote it, with its precautions, when the
follow-up starts. Answers are recorded on the case; a missed dose is not an alert. The daily
check (or, with dose reminders only, the day's last dose) is followed by the side-effect
question; a reaction is an emergency for the family, an urgent alert for staff, and stops the
reminders. A doctor can stop a course, and so can the family ("Stop reminders" on a
reminder, then "Yes, stop"); the medicine itself is not stopped. Nothing is sent while the
chatbot is stopped for the family or paused for everyone; a reminder that could not go out on time is not sent late. A
check-in for the same case that falls before the course ends is moved to the end of the course,
so the family is not asked twice. The wording is in the rulebook under `medicine`.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from shalamar import chatlog, clock, permissions, roles, urdu
from shalamar.plug import Exchange
from shalamar.replies import Reply
from shalamar_paediatrics.description import PROGRAMME as PAEDIATRIC

REMINDERS = ("dose", "daily", "both")
OPEN_HOURS = 24  # a typed "Given" answers a reminder sent within this long
MAX_TEXT = {"medicine": 80, "strength": 40, "dose": 40, "prescribed_by": 80}


def _rules(engine) -> dict:
    return engine.rules["medicine"]


def _tz(engine) -> tzinfo:
    """Pakistan time (TIME_ZONE): the dose times a doctor sets, and the course's days."""
    return clock.zone()


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _label(user: dict) -> str:
    j = roles.describe(user.get("job_title", ""))
    return user["name"] + (f" ({j['job_title_short']})" if j["job_title_short"] else "")


def can_prescribe(user: dict) -> bool:
    """The prescribe_medicine permission (config/access.yaml): doctors from Medical Officer /
    PG Trainee up; not House Officers, nurses or anyone else."""
    return permissions.has(user, "prescribe_medicine")


# ----------------------------------------------------------------------
# Words
# ----------------------------------------------------------------------


def _clock(hhmm: str) -> str:
    """ "20:00" -> "8:00 pm"."""
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def _day(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


def _times(course: dict) -> str:
    return ", ".join(_clock(t) for t in course["times"])


def describe(engine, course: dict) -> str:
    """ "Amoxicillin syrup 250 mg / 5 ml: 5 ml, 3 times a day, after food" - as the doctor wrote it."""
    how_often = "once a day" if course["per_day"] == 1 else f"{course['per_day']} times a day"
    food = _rules(engine)["food"].get(course["food"], "")
    name = " ".join(x for x in (course["medicine"], course["strength"]) if x)
    return f"{name}: {course['dose']}, {how_often}" + (f", {food}" if food else "")


def _end(course: dict) -> date:
    return date.fromisoformat(course["start_date"]) + timedelta(days=course["days"] - 1)


def _fill(engine, text: str, course: dict, child: str, **more) -> str:
    return text.format(
        name=child,
        medicine=describe(engine, course),
        days=course["days"],
        start=_day(date.fromisoformat(course["start_date"])),
        end=_day(_end(course)),
        times=_times(course),
        doctor=course["prescribed_by"],
        **more,
    )


def _child(store, course: dict) -> str:
    child = store.get_child(course["child_id"])
    return child.label if child else "your child"


# ----------------------------------------------------------------------
# A doctor starts and stops a course
# ----------------------------------------------------------------------


MAX_PER_DAY = 6


def _clean_times(raw, per_day: int) -> list[str] | str:
    """The dose times as "HH:MM", one per dose, in order through the day; or an error."""
    if not isinstance(raw, list) or len(raw) != per_day:
        return f"Give {per_day} dose time{'s' if per_day > 1 else ''}."
    out = []
    for t in raw:
        try:
            h, m = (int(x) for x in str(t).strip().split(":"))
        except ValueError:
            return "Dose times must be like 08:00."
        if not (0 <= h <= 23 and 0 <= m <= 59):
            return "Dose times must be like 08:00."
        out.append(f"{h:02d}:{m:02d}")
    if out != sorted(set(out)):
        return "Dose times must be different and in order through the day."
    return out


def _schedule(
    engine, course_id: str, start: date, days: int, times: list[str], reminder: str, now: datetime
) -> list[dict]:
    """Every reminder and daily check of the course still ahead of now, in UTC."""
    tz, after = _tz(engine), _rules(engine)["daily_after_minutes"]
    out: list[dict[str, Any]] = []
    for i in range(days):
        d = start + timedelta(days=i)
        at = [datetime.combine(d, datetime.strptime(t, "%H:%M").time(), tz) for t in times]
        if reminder in ("dose", "both"):
            out += [{"kind": "dose", "day": i + 1, "dose_time": t, "due": a} for t, a in zip(times, at, strict=True)]
        if reminder in ("daily", "both"):
            out.append(
                {"kind": "daily", "day": i + 1, "dose_time": times[-1], "due": at[-1] + timedelta(minutes=after)}
            )
    return [
        {
            "id": uuid.uuid4().hex,
            "course_id": course_id,
            "kind": p["kind"],
            "day": p["day"],
            "dose_time": p["dose_time"],
            "due_at": _iso(p["due"]),
        }
        for p in out
        if p["due"] >= now
    ]


def start(store, engine, user: dict, assessment_id: str, form: dict, *, now: datetime | None = None) -> dict:
    """A doctor adds a medicine to a case. Returns the case's medicine view, or an error."""
    from shalamar_paediatrics import admin

    now = now or _now()
    if not can_prescribe(user):
        return {"error": "Your role does not allow adding a medicine follow-up."}
    where = admin._where(store, assessment_id)
    if where is None:
        return {"error": "No such case."}
    household, channel, sender = where
    if not channel or not sender:
        return {"error": "There is no number on this case to send reminders to."}
    # Reminders are not sent while the chatbot is stopped or paused: do not promise them.
    if store.held(household):
        return {"error": "The chatbot is stopped for this family. Resume it first, then add the medicine."}
    if store.paused_all():
        return {"error": "The chatbot is paused for all families. Add the medicine once it is back on."}
    rules = _rules(engine)
    f = {k: " ".join(str((form or {}).get(k) or "").split()) for k in MAX_TEXT}
    if len(f["medicine"]) < 2:
        return {"error": "Enter the medicine's name."}
    if not f["dose"]:
        return {"error": "Enter the dose (for example 5 ml, or 1 tablet)."}
    for k, n in MAX_TEXT.items():
        if len(f[k]) > n:
            return {"error": f"{k.replace('_', ' ').capitalize()}: at most {n} characters."}
    try:
        per_day = int((form or {}).get("per_day") or "")
        days = int((form or {}).get("days") or "")
    except (TypeError, ValueError):
        return {"error": "Choose how many times a day, and for how many days."}
    if not 1 <= per_day <= MAX_PER_DAY:
        return {"error": f"Times a day must be between 1 and {MAX_PER_DAY}."}
    if not 1 <= days <= rules["max_days"]:
        return {"error": f"Days must be between 1 and {rules['max_days']}."}
    times = _clean_times((form or {}).get("times"), per_day)
    if isinstance(times, str):
        return {"error": times}
    food = (form or {}).get("food") or ""
    if food not in ("", "before", "after"):
        return {"error": "Choose before food, after food, or not stated."}
    reminder = (form or {}).get("reminder") or ""
    if reminder not in REMINDERS:
        return {"error": "Choose the reminders: at each dose, a daily check, or both."}
    today = now.astimezone(_tz(engine)).date()
    try:
        first = date.fromisoformat(str((form or {}).get("start_date") or ""))
    except ValueError:
        return {"error": "Choose the start date."}
    if not today <= first <= today + timedelta(days=7):
        return {"error": "The start date must be today or within the next 7 days."}
    case = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (assessment_id,)).fetchone()
    course_id = uuid.uuid4().hex
    prompts = _schedule(engine, course_id, first, days, times, reminder, now)
    if not prompts:
        return {"error": "Every reminder time has already passed. Choose a later start date."}
    course = store.add_medicine_course(
        {
            "id": course_id,
            "assessment_id": assessment_id,
            "child_id": case["child_id"],
            "channel": channel,
            "sender_id": sender,
            "medicine": f["medicine"],
            "strength": f["strength"],
            "dose": f["dose"],
            "per_day": per_day,
            "times": json.dumps(times),
            "food": food,
            "days": days,
            "start_date": first.isoformat(),
            "reminder": reminder,
            "prescribed_by": f["prescribed_by"] or _label(user),
            "entered_by": _label(user),
            "entered_by_id": user.get("id", ""),
            "created_at": _iso(now),
        },
        prompts,
    )
    child = _child(store, course)
    # The family hears it from the start: the medicine as written, when, and how to give it.
    text = "\n\n".join(
        [
            _fill(engine, rules["started"], course, child),
            _fill(engine, rules["how"][reminder], course, child),
            rules["precautions_heading"]
            + "\n"
            + "\n".join("- " + _fill(engine, x, course, child) for x in rules["precautions"]),
        ]
    )
    store.queue_out(channel, sender, text)
    _note(store, channel, sender, text, course_id, assessment_id)
    # A check-in for this case that falls before the course ends waits for its end.
    last_due = max(p["due_at"] for p in prompts)
    moved = store.db.execute(
        """UPDATE checkin SET due_at=?, note='moved to the end of the medicine course'
            WHERE assessment_id=? AND status='scheduled' AND due_at<?""",
        (_iso(datetime.fromisoformat(last_due) + timedelta(hours=1)), assessment_id, last_due),
    ).rowcount
    store.db.commit()
    store.audit(
        "medicine_started",
        child_id=case["child_id"],
        detail=f"{assessment_id} {{words}}",
        words=f"{describe(engine, course)}, {days} days, reminders {reminder}, "
        f"prescribed by {course['prescribed_by']}, entered by {user['name']}"
        + ("; check-in moved to the end of the course" if moved else ""),
        actor=user["username"],
    )
    return {"ok": True, **view(store, engine, user, assessment_id)}


def stop(store, engine, user: dict, course_id: str) -> dict:
    course = store.medicine_course(course_id)
    if course is None:
        return {"error": "No such medicine follow-up."}
    if not can_prescribe(user):
        return {"error": "Your role does not allow stopping a medicine follow-up."}
    if course["status"] != "active":
        return {"error": "These reminders have already ended."}
    store.update_medicine_course(course_id, status="stopped", stopped_by=_label(user), stopped_at=_iso(_now()))
    store.skip_medicine_prompts(course_id, f"stopped by {user['name']}")
    text = _fill(engine, _rules(engine)["stopped_by_doctor"], course, _child(store, course))
    store.queue_out(course["channel"], course["sender_id"], text)
    _note(store, course["channel"], course["sender_id"], text, course_id, course["assessment_id"])
    store.audit(
        "medicine_stopped",
        child_id=course["child_id"],
        detail=f"{course['assessment_id']} {{words}} by {user['name']}",
        words=describe(engine, course),
        actor=user["username"],
    )
    return {"ok": True, **view(store, engine, user, course["assessment_id"])}


def view(store, engine, user: dict, assessment_id: str) -> dict:
    """The case's courses with what the family answered, and what this person may do."""
    rules = _rules(engine)
    courses = []
    for c in store.medicine_courses(assessment_id):
        prompts = store.medicine_prompts(c["id"])
        answered = Counter((p["kind"], p["answer"]) for p in prompts)
        courses.append(
            {
                **c,
                "text": describe(engine, c),
                "end_date": _end(c).isoformat(),
                "given": answered["dose", "given"],
                "missed": answered["dose", "missed"],
                "daily_all": answered["daily", "all"],
                "daily_some": answered["daily", "some"],
                "daily_stopped": answered["daily", "stopped"],
                "reaction": answered["side", "reacted"],
                "sent": sum(1 for p in prompts if p["status"] in ("sent", "answered")),
                "waiting": sum(1 for p in prompts if p["status"] == "scheduled"),
                "answers": [
                    {
                        "kind": p["kind"],
                        "day": p["day"],
                        "time": p["dose_time"],
                        "answer": p["answer"],
                        "at": p["answered_at"],
                    }
                    for p in prompts
                    if p["status"] == "answered"
                ],
            }
        )
    return {
        "courses": courses,
        "can_prescribe": can_prescribe(user),
        "default_times": {str(k): v for k, v in rules["default_times"].items()},
        "today": _now().astimezone(_tz(engine)).date().isoformat(),
        "max_days": rules["max_days"],
        "prescriber": _label(user),
    }


# ----------------------------------------------------------------------
# Sending reminders (from the check-in loop of each channel's process)
# ----------------------------------------------------------------------


def _question(text: str, prompt_id: str, options: dict):

    return Reply(
        "question",
        text,
        {"options": [{"id": f"med:{key}:{prompt_id}", "label": label} for key, label in options.items()]},
    )


def _prompt_reply(engine, store, course: dict, prompt: dict):
    rules, child = _rules(engine), _child(store, course)
    if prompt["kind"] == "dose":
        return _question(
            _fill(engine, rules["dose"], course, child, time=_clock(prompt["dose_time"])),
            prompt["id"],
            rules["dose_options"],
        )
    if prompt["kind"] == "daily":
        return _question(
            _fill(engine, rules["daily"], course, child, day=prompt["day"]), prompt["id"], rules["daily_options"]
        )
    if prompt["kind"] == "stop":
        return _question(_fill(engine, rules["stop_ask"], course, child), prompt["id"], rules["stop_options"])
    return _question(_fill(engine, rules["side"], course, child), prompt["id"], rules["side_options"])


def run_due(store, conv, channel: str, deliver, *, now: datetime | None = None) -> list[str]:
    """Send the reminders and daily checks that have fallen due on this channel.
    `deliver(sender_id, replies)` sends them. Returns what was done, for the log."""
    if not hasattr(store, "due_medicine_prompts") or conv.paused_all():
        return []  # paused for everyone: nothing goes out (late ones are then not sent)
    engine, now = conv.engine, now or _now()
    late = timedelta(hours=_rules(engine)["late_hours"])
    done = []
    for p in store.due_medicine_prompts(channel, _iso(now)):
        course = store.medicine_course(p["course_id"])
        if course["status"] != "active":
            store.update_medicine_prompt(p["id"], status="skipped", note="follow-up ended")
            continue
        if now - datetime.fromisoformat(p["due_at"]) > late:
            store.update_medicine_prompt(p["id"], status="skipped", note="not sent in time")
            continue
        if store.consent(course["sender_id"], PAEDIATRIC) == "withdrawn":
            store.update_medicine_prompt(p["id"], status="skipped", note="withdrawn from the study")
            continue
        if conv.stopped(channel, course["sender_id"]):
            store.update_medicine_prompt(p["id"], status="skipped", note="chatbot stopped by staff")
            continue
        reply = _prompt_reply(engine, store, course, p)
        urdu.for_family(store, course["sender_id"], [reply])
        # deliver returns False when the message did not go (staff are alerted by the sender);
        # anything else (None from a sender that does not say) counts as sent.
        if deliver(course["sender_id"], [reply]) is False:
            store.update_medicine_prompt(p["id"], status="failed", note="could not be delivered")
            done.append(f"{course['id']} medicine {p['kind']} not delivered")
            continue
        store.update_medicine_prompt(p["id"], status="sent", sent_at=_iso(now))
        asked = Reply("question", reply.text, {"options": reply.data["options"]})
        conv.keep(channel, course["sender_id"], _exchange(course, None, [asked]))
        done.append(f"{p['id']} medicine {p['kind']} sent")
    # A course whose every message has gone out (or been withdrawn) has finished.
    for cid in {
        p["course_id"]
        for p in store.db.execute(
            "SELECT course_id FROM medicine_prompt GROUP BY course_id HAVING SUM(status='scheduled') = 0"
        )
    }:
        c = store.medicine_course(cid)
        if c and c["status"] == "active" and c["channel"] == channel:
            store.update_medicine_course(cid, status="finished")
    return done


# ----------------------------------------------------------------------
# The family's answers
# ----------------------------------------------------------------------


def _labels(engine) -> dict:
    """Each button's words -> (kind, answer), so a typed "Given" counts as a tap."""
    rules = _rules(engine)
    out = {}
    for kind, block in (
        ("dose", "dose_options"),
        ("daily", "daily_options"),
        ("side", "side_options"),
        ("stop", "stop_options"),
    ):
        for key, label in rules[block].items():
            out[label.strip().lower()] = (kind, key)
    return out


# A typed yes or no ("no", "haan", "nahi") to the reminder the family was sent last, as the
# buttons would answer it. Only when that reminder is the newest message they were sent, so an
# answer to a question in a check is never taken by a reminder (found on a phone test: "no" to the
# side-effects question was read as a reply to something else).
_YES_NO_KEYS = {"dose": ("given", "missed"), "daily": ("all", "some"), "side": ("reacted", "not_reacted")}


def _typed_yes_no(conv, channel: str, sender_id: str, said: str, now: datetime):
    from shalamar_paediatrics.answers import parse_answer

    value, understood = parse_answer({"type": "bool", "polarity": "yes"}, said)
    if not understood or value is None:
        return None
    store = conv.store
    since = _iso(now - timedelta(hours=OPEN_HOURS))
    newest = next(iter(store.open_medicine_prompts(channel, sender_id, since)), None)
    if newest is None or newest["kind"] not in _YES_NO_KEYS:
        return None
    last = store.last_sent(channel, sender_id)
    options = (last["data"] if last else {}).get("options") or []
    if not any(str(o.get("id", "")).endswith(f":{newest['id']}") for o in options):
        return None
    yes_key, no_key = _YES_NO_KEYS[newest["kind"]]
    return newest["kind"], yes_key if value else no_key


def answer(conv, channel: str, sender_id: str, text: str, *, now: datetime | None = None):
    """The family's answer to a medicine reminder, or None if the message is not one.
    Kept and answered here, on the course's case, so the conversation the family may be in
    the middle of (a new check) is not disturbed."""
    store, engine = conv.store, conv.engine
    if not hasattr(store, "open_medicine_prompts"):
        return None
    now = now or _now()
    said = (text or "").strip()
    prompt = None
    if said.startswith("med:") and said.count(":") == 2:
        _, key, prompt_id = said.split(":")
        prompt = store.medicine_prompt(prompt_id)
        if prompt is None:
            return None
    else:
        found = _labels(engine).get(said.lower()) or _typed_yes_no(conv, channel, sender_id, said, now)
        if found is None:
            return None
        kind, key = found
        since = _iso(now - timedelta(hours=OPEN_HOURS))
        kinds = ("dose", "side") if key == "stop" else (kind,)  # "Stop reminders" is on both
        prompt = next((p for p in store.open_medicine_prompts(channel, sender_id, since) if p["kind"] in kinds), None)
        if prompt is None:
            return None
    course = store.medicine_course(prompt["course_id"])
    if course is None or course["channel"] != channel or course["sender_id"] != sender_id:
        return None
    rules, child = _rules(engine), _child(store, course)
    allowed = {
        "dose": rules["dose_options"],
        "daily": rules["daily_options"],
        "side": rules["side_options"],
        "stop": rules["stop_options"],
    }[prompt["kind"]]
    if key not in allowed:
        return None

    if prompt["status"] != "sent":
        replies = [Reply("note", rules["already"])]
        conv.keep(course["channel"], course["sender_id"], _exchange(course, said, replies))
        return replies
    store.update_medicine_prompt(prompt["id"], status="answered", answer=key, answered_at=_iso(now))
    store.audit(
        "medicine_answer",
        channel=channel,
        sender_id=sender_id,
        child_id=course["child_id"],
        detail=f"{course['assessment_id']} {{words}} day {prompt['day']} {prompt['kind']}: {allowed[key]}",
        words=course["medicine"],
    )
    if key == "stop":
        # Asked once more, so a stray tap does not end the reminders.
        replies = [_ask_stop(store, engine, course, prompt["day"], now)]
    elif prompt["kind"] == "stop":
        if key == "confirm" and course["status"] == "active":
            _family_stops(store, engine, course, now)
            replies = [Reply("note", _fill(engine, rules["stop_done"], course, child))]
        elif key == "confirm":
            replies = [Reply("note", rules["already"])]
        else:
            replies = [Reply("note", rules["stop_kept"])]
    elif prompt["kind"] == "dose":
        replies = [Reply("note", _fill(engine, rules[key], course, child))]
        # Dose reminders only: the side-effect question follows the day's last dose.
        if course["reminder"] == "dose" and prompt["dose_time"] == course["times"][-1]:
            replies.append(_side(store, engine, course, prompt["day"], now))
    elif prompt["kind"] == "daily":
        replies = [
            Reply("note", _fill(engine, rules[key], course, child)),
            _side(store, engine, course, prompt["day"], now),
        ]
    elif key == "reacted":
        replies = [Reply("note", _fill(engine, rules["reaction"], course, child), {"emergency": True})]
        # A reaction stops the reminders: no one should be reminded to give it again.
        store.update_medicine_course(
            course["id"], status="stopped", stopped_by="reaction reported by the family", stopped_at=_iso(now)
        )
        store.skip_medicine_prompts(course["id"], "reaction reported by the family")
        store.add_alert(
            "medicine_reaction",
            f"Reaction to a medicine reported: {child}",
            level="bad",
            detail=f"{describe(engine, course)}. Rash, swelling of the face or lips, or difficulty breathing. "
            f"Family told to stop it and come to emergency; reminders stopped.",
            case_ref=course["assessment_id"],
            subject=course["child_id"],
            sender_id=sender_id,
            key=f"medicine_reaction:{prompt['id']}",
            programme=PAEDIATRIC,
        )
        store.audit(
            "medicine_reaction",
            channel=channel,
            sender_id=sender_id,
            child_id=course["child_id"],
            detail=f"{course['assessment_id']} {{words}}: reminders stopped",
            words=course["medicine"],
        )
    else:
        replies = [Reply("note", rules["no_reaction"])]
    conv.keep(course["channel"], course["sender_id"], _exchange(course, said, replies))
    return replies


def _ask_stop(store, engine, course: dict, day: int, now: datetime):
    """The "Stop the reminders?" question, recorded as its own message so the answer is kept."""
    prompt = {
        "id": uuid.uuid4().hex,
        "course_id": course["id"],
        "kind": "stop",
        "day": day,
        "dose_time": "",
        "due_at": _iso(now),
        "status": "sent",
        "sent_at": _iso(now),
    }
    store.add_medicine_prompt(prompt)
    return _prompt_reply(engine, store, course, prompt)


def _family_stops(store, engine, course: dict, now: datetime) -> None:
    """The family stopped the reminders: the case shows it; no alert (staff see it there)."""
    store.update_medicine_course(course["id"], status="stopped", stopped_by="the family", stopped_at=_iso(now))
    store.skip_medicine_prompts(course["id"], "stopped by the family")
    store.audit(
        "medicine_stopped_by_family",
        channel=course["channel"],
        sender_id=course["sender_id"],
        child_id=course["child_id"],
        detail=f"{course['assessment_id']} {{words}}",
        words=describe(engine, course),
    )


def _side(store, engine, course: dict, day: int, now: datetime):
    """The side-effect question, recorded as its own message so its answer is kept."""
    prompt = {
        "id": uuid.uuid4().hex,
        "course_id": course["id"],
        "kind": "side",
        "day": day,
        "dose_time": "",
        "due_at": _iso(now),
        "status": "sent",
        "sent_at": _iso(now),
    }
    store.add_medicine_prompt(prompt)
    return _prompt_reply(engine, store, course, prompt)


def _exchange(course: dict, said: str | None, replies) -> Exchange:
    """A medicine exchange for the conversation log, kept under the medicine's own case (not the
    check the family is on now), each part marked as the medicine's, as it was sent."""
    mark = {"medicine": course["id"]}
    return Exchange(said, tuple(replies), case=course["assessment_id"], fields=mark if said is not None else {},
                    sent_fields=mark, as_seen=False, attach=False)  # fmt: skip


def _note(store, channel: str, sender: str, text: str, course_id: str, case: str) -> None:
    """A note staff's action sends the family (a course started or stopped), in the log."""
    exchange = Exchange(None, (Reply("note", text),), case=case, sent_fields={"medicine": course_id}, as_seen=False,
                        attach=False)  # fmt: skip
    chatlog.keep(store, channel, sender, exchange, programme=PAEDIATRIC, require_enrolment=False)
