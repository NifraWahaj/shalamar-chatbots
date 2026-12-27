"""Medicine reminders, for any chatbot that declares its words for them (plug.Reminders).

After a family is seen, a doctor (the prescribe_medicine permission) adds each medicine they
prescribed on the case: its name, strength, dose, how many times a day and at what times, before or
after food, for how many days, from when, and how to remind the family:

    dose    a reminder at each dose time: given, or missed
    daily   one check a day, after the last dose: all given, some missed, or stopped giving
    both    both of these

The family is told the medicine exactly as the doctor wrote it, with what to remember, when the
reminders start. Answers are recorded on the case; a missed dose is not an alert. The daily check
(or, with dose reminders only, the day's last dose) is followed by the chatbot's question about a
reaction; one reported is an urgent alert for staff, and stops the reminders. A doctor can stop a
course, and so can the family (asked once more first); the medicine itself is not stopped. Nothing is
sent while the chatbot is stopped for the family or paused for everyone, once they are withdrawn from
the study, or while a doctor is talking with them (unless the chatbot answers such families itself);
a reminder that could not go out on time is not sent late.

Every word a family reads is the chatbot's own: nothing here has wording to fall back on. The
courses and what was sent for them are in the platform's store (store/medicine.py). A doctor's
actions come from the staff pages (api_v2.py); the sending and the family's answers from the router.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from typing import Any

from shalamar import cases, chatlog, clock, lines, permissions, plug, roles
from shalamar.paths import ROOT
from shalamar.plug import Exchange, Reminders
from shalamar.replies import Reply

log = logging.getLogger(__name__)

KINDS = ("dose", "daily", "both")
TAP = "med:"  # what the id of a reminder's button starts with
OPEN_HOURS = 24  # a typed "Given" answers a reminder sent within this long
MAX_TEXT = {"medicine": 80, "strength": 40, "dose": 40, "prescribed_by": 80}
WITHDRAWN = "withdrawn from the study"


_say = lines.lookup(ROOT / "languages")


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


# ---- words -------------------------------------------------------------------------------------


def _clock(hhmm: str) -> str:
    """ "20:00" -> "8:00 pm"."""
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def _day(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


def describe(words: Reminders, course: Mapping[str, Any]) -> str:
    """ "Amoxicillin syrup 250 mg / 5 ml: 5 ml, 3 times a day, after food" - as the doctor wrote it."""
    how_often = (
        _say("medicine.once_a_day")
        if course["per_day"] == 1
        else _say("medicine.times_a_day").format(n=course["per_day"])
    )
    food = words.food.get(course["food"], "")
    name = " ".join(x for x in (course["medicine"], course["strength"]) if x)
    return f"{name}: {course['dose']}, {how_often}" + (f", {food}" if food else "")


def _end(course: Mapping[str, Any]) -> date:
    return date.fromisoformat(course["start_date"]) + timedelta(days=course["days"] - 1)


def _fill(words: Reminders, text: str, course: Mapping[str, Any], **more: Any) -> str:
    return text.format(
        name=course["name"],
        medicine=describe(words, course),
        days=course["days"],
        start=_day(date.fromisoformat(course["start_date"])),
        end=_day(_end(course)),
        times=", ".join(_clock(t) for t in course["times"]),
        doctor=course["prescribed_by"],
        **more,
    )


def _started(words: Reminders, course: Mapping[str, Any]) -> str:
    """What the family is told as the reminders start: the medicine as written, when, how they
    will be reminded, and what to remember."""
    return "\n\n".join(
        [
            _fill(words, words.started, course),
            _fill(words, words.how[course["reminder"]], course),
            words.remember_heading + "\n" + "\n".join("- " + _fill(words, x, course) for x in words.remember),
        ]
    )


def _question(words: Reminders, course: Mapping[str, Any], message: Mapping[str, Any]) -> Reply:
    kind = message["kind"]
    more = {"dose": {"time": _clock(message["dose_time"] or "00:00")}, "daily": {"day": message["day"]}}.get(kind, {})
    options = [{"id": f"{TAP}{key}:{message['id']}", "label": label} for key, label in words.buttons(kind).items()]
    return Reply("question", _fill(words, words.question(kind), course, **more), {"options": options})


# ---- a doctor starts and stops a course --------------------------------------------------------


def _clean_times(raw: Any, per_day: int) -> list[str] | str:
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


def schedule(words: Reminders, start: date, days: int, times: list[str], reminder: str, now: datetime) -> list[dict]:
    """Every reminder and daily check of a course still ahead of now, in UTC. The dose times a doctor
    sets, and the course's days, are in Pakistan time (TIME_ZONE)."""
    tz, after = clock.zone(), timedelta(minutes=words.daily_after_minutes)
    out: list[tuple[str, int, str, datetime]] = []
    for i in range(days):
        d = start + timedelta(days=i)
        at = [datetime.combine(d, datetime.strptime(t, "%H:%M").time(), tz) for t in times]
        if reminder in ("dose", "both"):
            out += [("dose", i + 1, t, a) for t, a in zip(times, at, strict=True)]
        if reminder in ("daily", "both"):
            out.append(("daily", i + 1, times[-1], at[-1] + after))
    return [
        {"id": uuid.uuid4().hex, "kind": kind, "day": day, "dose_time": t, "due_at": _iso(due)}
        for kind, day, t, due in out
        if due >= now
    ]


def _checked(words: Reminders, user: dict, form: Mapping[str, Any], now: datetime) -> dict | str:
    """The course as the doctor filled it in, or what is wrong with it."""
    f = {k: " ".join(str(form.get(k) or "").split()) for k in MAX_TEXT}
    if len(f["medicine"]) < 2:
        return "Enter the medicine's name."
    if not f["dose"]:
        return "Enter the dose (for example 5 ml, or 1 tablet)."
    for k, n in MAX_TEXT.items():
        if len(f[k]) > n:
            return f"{k.replace('_', ' ').capitalize()}: at most {n} characters."
    try:
        per_day, days = int(form.get("per_day") or ""), int(form.get("days") or "")
    except (TypeError, ValueError):
        return "Choose how many times a day, and for how many days."
    if not 1 <= per_day <= words.max_per_day:
        return f"Times a day must be between 1 and {words.max_per_day}."
    if not 1 <= days <= words.max_days:
        return f"Days must be between 1 and {words.max_days}."
    times = _clean_times(form.get("times"), per_day)
    if isinstance(times, str):
        return times
    food = form.get("food") or ""
    if food not in ("", *words.food):
        return "Choose before food, after food, or not stated."
    reminder = form.get("reminder") or ""
    if reminder not in KINDS:
        return "Choose the reminders: at each dose, a daily check, or both."
    today = now.astimezone(clock.zone()).date()
    try:
        first = date.fromisoformat(str(form.get("start_date") or ""))
    except ValueError:
        return "Choose the start date."
    if not today <= first <= today + timedelta(days=7):
        return "The start date must be today or within the next 7 days."
    return {
        **f,
        "prescribed_by": f["prescribed_by"] or _label(user),
        "per_day": per_day,
        "times": times,
        "food": food,
        "days": days,
        "start_date": first.isoformat(),
        "reminder": reminder,
    }


def start(
    store: Any,
    calls: plug.Calls,
    user: dict,
    case: cases.Case,
    form: Mapping[str, Any] | None,
    *,
    now: datetime | None = None,
) -> dict:
    """A doctor adds a medicine to a case. Returns the case's medicine view, or an error."""
    now = now or _now()
    words = _words(case.programme)
    if words is None:
        return {"error": "This chatbot has no medicine reminders."}
    if not can_prescribe(user):
        return {"error": "Your role does not allow adding a medicine follow-up."}
    where = cases.reach(store, calls, case)
    if where is None:
        return {"error": "Case not found."}
    if not where.channel or not where.sender:
        return {"error": "There is no number on this case to send reminders to."}
    # Reminders are not sent while the chatbot is stopped or paused: do not promise them.
    if store.held(where.household, case.programme):
        return {"error": "The chatbot is stopped for this family. Resume it first, then add the medicine."}
    if store.paused(case.programme):
        return {"error": "The chatbot is paused for all families. Add the medicine once it is back on."}
    if store.consent(where.sender, case.programme) == "withdrawn":
        return {"error": "This family has withdrawn from the study: no reminders can be sent."}
    course = _checked(words, user, form or {}, now)
    if isinstance(course, str):
        return {"error": course}
    name = cases.patient(calls, case.programme, case.ref)
    if not name and words.names_patient:
        return {"error": "This case has no patient's name, which the reminders give."}
    first, days, times, reminder = (course[k] for k in ("start_date", "days", "times", "reminder"))
    messages = schedule(words, date.fromisoformat(first), days, times, reminder, now)
    if not messages:
        return {"error": "Every reminder time has already passed. Choose a later start date."}
    course = {
        "id": uuid.uuid4().hex,
        "programme": case.programme,
        "case_ref": case.ref,
        "case_number": case.number,
        "subject": cases.subject(calls, case),
        "name": name,
        "channel": where.channel,
        "sender_id": where.sender,
        **course,
        "entered_by": _label(user),
        "entered_by_id": user.get("id", ""),
        "created_at": _iso(now),
    }
    store.add_reminder_course({**course, "times": json.dumps(times)}, messages)
    _tell(store, course, _started(words, course))
    last = datetime.fromisoformat(max(m["due_at"] for m in messages))
    store.audit(
        "medicine_started",
        subject=course["subject"],
        detail=f"{_named(calls, course)} {{words}}",
        words=f"{describe(words, course)}, {days} days, reminders {reminder}, "
        f"prescribed by {course['prescribed_by']}, entered by {user['name']}"
        + ("; check-in moved to the end of the course" if _chatbot_told(calls, case, last) else ""),
        actor=user["username"],
        home=where.household,
    )
    return {"ok": True, **view(store, user, case)}


def _chatbot_told(calls: plug.Calls, case: cases.Case, until: datetime) -> bool:
    """The chatbot told of the course (its optional `medicine_started`), to move a check-in of its own
    past its end; whether it did."""
    if not calls.has(case.programme, "medicine_started"):
        return False
    try:
        return bool(calls(case.programme, "medicine_started", case.ref, until))
    except (plug.Calls.Failed, plug.Refused):  # logged; the reminders stand
        return False


def stop(store: Any, calls: plug.Calls, user: dict, case: cases.Case, course_id: str) -> dict:
    words, course = _words(case.programme), store.reminder_course(course_id)
    if words is None or course is None or (course["programme"], course["case_ref"]) != (case.programme, case.ref):
        return {"error": "Medicine follow-up not found."}
    if not can_prescribe(user):
        return {"error": "Your role does not allow stopping a medicine follow-up."}
    if course["status"] != "active":
        return {"error": "These reminders have already ended."}
    course = _as_now(calls, course)
    store.end_reminder_course(course_id, by=_label(user), at=_iso(_now()), note=f"stopped by {user['name']}")
    _tell(store, course, _fill(words, words.stopped_by_doctor, course))
    where = cases.reach(store, calls, case)
    store.audit(
        "medicine_stopped",
        subject=course["subject"],
        detail=f"{_named(calls, course)} {{words}} by {user['name']}",
        words=describe(words, course),
        actor=user["username"],
        home=where.household if where else "",
    )
    return {"ok": True, **view(store, user, case)}


def _words(programme: str) -> Reminders | None:
    from shalamar import programmes

    return next((d.reminders for d in programmes.described() if d.programme == programme), None)


def _named(calls: plug.Calls, course: Mapping[str, Any]) -> str:
    """How the course's case is named in the Audit Log: by its number and programme, or by its
    chatbot's own id where the chatbot names its own cases there (cases.Case.logged)."""
    if calls.has(course["programme"], "audit_names"):
        return course["case_ref"]
    return f"{course['case_number']} {course['programme']}"


def _as_now(calls: plug.Calls, course: dict) -> dict:
    """The course with who its case is about as its chatbot has them now (a name corrected, a check
    moved to the right child); as they were when it started if the chatbot does not answer."""
    case = cases.Case(course["programme"], course["case_ref"], course["case_number"])
    return {
        **course,
        "name": cases.patient(calls, case.programme, case.ref) or course["name"],
        "subject": cases.subject(calls, case) or course["subject"],
    }


def _tell(store: Any, course: Mapping[str, Any], text: str) -> None:
    """What the family is told of a doctor's action, sent the way staff messages are."""
    store.queue_out(course["channel"], course["sender_id"], text)
    chatlog.keep(store, course["channel"], course["sender_id"], exchange(course, None, [Reply("note", text)]),
                 programme=course["programme"], require_enrolment=False)  # fmt: skip


def view(store: Any, user: dict, case: cases.Case) -> dict:
    """The case's courses with what the family answered, and what this person may do."""
    words = _words(case.programme)
    if words is None:
        raise LookupError(f"{case.programme} has no medicine reminders")
    courses = []
    for c in store.reminder_courses(case.programme, case.ref):
        messages = store.reminder_messages(c["id"])
        answered = Counter((m["kind"], m["answer"]) for m in messages)
        courses.append(
            {
                **c,
                "text": describe(words, c),
                "end_date": _end(c).isoformat(),
                "given": answered["dose", "given"],
                "missed": answered["dose", "missed"],
                "daily_all": answered["daily", "all"],
                "daily_some": answered["daily", "some"],
                "daily_stopped": answered["daily", "stopped"],
                "reaction": answered["side", "reacted"],
            }
        )
    return {
        "courses": courses,
        "can_prescribe": can_prescribe(user),
        "default_times": {str(k): list(v) for k, v in words.times.items()},
        "today": _now().astimezone(clock.zone()).date().isoformat(),
        "max_days": words.max_days,
        "max_per_day": words.max_per_day,
        "prescriber": _label(user),
        "reaction_told": words.reaction_told,
    }


# ---- sending (the router's scheduled round) ----------------------------------------------------


def run_due(
    store: Any,
    programme: str,
    words: Reminders,
    channel: str,
    deliver: Callable[[dict, list[Reply]], bool],
    *,
    calls: plug.Calls,
    held: Callable[[str], bool],
    lock: Callable[[str], AbstractContextManager],
    now: datetime,
) -> list[str]:
    """Send this programme's reminders and daily checks that have fallen due on this channel, each
    under the number's own lock, so a message from the family waits for it. `deliver(course, replies)`
    sends them (the course with this reminder's `message_id`), and is False if they did not go; `held(number)`: staff have the family. Returns what
    was done, for the log."""
    late, done = timedelta(hours=words.late_hours), []
    for due in store.due_reminder_messages(programme, channel, _iso(now)):
        with lock(due["sender_id"]):
            message = store.reminder_message(due["id"])
            course = store.reminder_course(message["course_id"]) if message else None
            if not course or message["status"] != "scheduled":
                continue  # answered for, or the family removed, since the round began
            why_not = (
                "follow-up ended" if course["status"] != "active"
                else "not sent in time" if now - datetime.fromisoformat(message["due_at"]) > late
                else WITHDRAWN if store.consent(course["sender_id"], programme) == "withdrawn"
                else "chatbot stopped by staff" if held(course["sender_id"])
                else ""
            )  # fmt: skip
            if why_not:
                store.update_reminder_message(message["id"], status="skipped", note=why_not)
            elif (
                deliver({**course, "message_id": message["id"]}, [_question(words, _as_now(calls, course), message)])
                is False
            ):
                store.update_reminder_message(message["id"], status="failed", note="could not be delivered")
                done.append(f"{course['id']} medicine {message['kind']} not delivered")
            else:
                store.update_reminder_message(message["id"], status="sent", sent_at=_iso(now))
                done.append(f"{message['id']} medicine {message['kind']} sent")
    store.finish_reminder_courses(programme, channel)
    return done


def not_delivered(store: Any, message_id: str) -> dict | None:
    """WhatsApp took this reminder and reported later that it never arrived: not shown as sent. The
    reminder's course; None if it is no longer on record."""
    message = store.reminder_message(message_id)
    if message is None:
        return None
    if message["status"] == "sent":
        store.update_reminder_message(message_id, status="failed", note="could not be delivered")
    return store.reminder_course(message["course_id"])


# ---- the family's answers ----------------------------------------------------------------------

# A typed yes or no to the reminder the family was sent last, as the buttons would answer it. Only
# when that reminder is the newest message they were sent, so an answer to a question in a check is
# never taken by a reminder (found on a phone test: "no" to the side-effects question was read as a
# reply to something else). Which words are a yes or a no is the chatbot's (its `yes_or_no` hook).
_YES_NO = {"dose": ("given", "missed"), "daily": ("all", "some"), "side": ("reacted", "not_reacted")}


def waiting(store: Any, channel: str, number: str, now: datetime) -> list[str]:
    """The programmes whose reminders this number was sent and has not answered, latest first."""
    sent = store.open_reminder_messages(channel, number, _iso(now - timedelta(hours=OPEN_HOURS)))
    return list(dict.fromkeys(m["programme"] for m in sent))


def _tapped(store: Any, said: str) -> tuple[dict | None, str]:
    _, key, message_id = said.split(":")
    return store.reminder_message(message_id), key


def _typed(
    store: Any,
    words: Mapping[str, Reminders],
    channel: str,
    number: str,
    said: str,
    yes_or_no: Callable[[str, str], bool | None],
    now: datetime,
) -> tuple[dict | None, str]:
    """The reminder these words answer, newest first, and which of its buttons they mean."""
    unanswered = [
        m
        for m in store.open_reminder_messages(channel, number, _iso(now - timedelta(hours=OPEN_HOURS)))
        if m["programme"] in words
    ]
    for m in unanswered:
        for key, label in words[m["programme"]].buttons(m["kind"]).items():
            if label.strip().lower() == said.lower():
                return m, key
    if unanswered and unanswered[0]["kind"] in _YES_NO:
        newest = unanswered[0]
        options = ((store.last_sent(channel, number) or {}).get("data") or {}).get("options") or []
        if any(str(o.get("id", "")).endswith(f":{newest['id']}") for o in options):
            value = yes_or_no(newest["programme"], said)
            if value is not None:
                return newest, _YES_NO[newest["kind"]][0 if value else 1]
    return None, ""


def answer(
    store: Any,
    words: Mapping[str, Reminders],
    channel: str,
    number: str,
    text: str | None,
    *,
    calls: plug.Calls,
    yes_or_no: Callable[[str, str], bool | None],
    held: Callable[[str], bool] = lambda programme: False,
    now: datetime,
) -> tuple[dict, list[Reply]] | None:
    """The family's answer to a reminder, recorded: its course and what to reply; None if the message
    is not one. `words`: the programmes whose reminders this number may answer; of one that is `held`
    for the family, only a tap on "reacted", which cannot wait for staff to read it. Kept on the
    course's own case, so whatever else the family is in the middle of is not disturbed."""
    said = (text or "").strip()
    if not said or not words:
        return None
    if said.startswith(TAP) and said.count(":") == 2:
        message, key = _tapped(store, said)
    else:
        message, key = _typed(store, words, channel, number, said, yes_or_no, now)
    course = store.reminder_course(message["course_id"]) if message else None
    if message is None or course is None or (course["channel"], course["sender_id"]) != (channel, number):
        return None
    mine = words.get(course["programme"])
    if mine is None or key not in mine.buttons(message["kind"]):
        return None
    if held(course["programme"]) and not (key == "reacted" and said.startswith(TAP)):
        return None
    course = _as_now(calls, course)
    if message["status"] != "sent":
        return course, [Reply("note", mine.already)]
    store.update_reminder_message(message["id"], status="answered", answer=key, answered_at=_iso(now))
    store.audit(
        "medicine_answer",
        channel=channel,
        sender_id=number,
        subject=course["subject"],
        detail=f"{_named(calls, course)} {{words}} day {message['day']} {message['kind']}: "
        f"{mine.buttons(message['kind'])[key]}",
        words=course["medicine"],
    )
    return course, _replies(store, mine, calls, course, message, key, now)


def _replies(
    store: Any, words: Reminders, calls: plug.Calls, course: dict, message: dict, key: str, now: datetime
) -> list[Reply]:
    """What the family is told for this answer, and what follows from it."""
    kind = message["kind"]

    def ask(what: str) -> Reply:
        """The next question, recorded as a message of its own so its answer is kept."""
        asked = {"id": uuid.uuid4().hex, "course_id": course["id"], "kind": what, "day": message["day"],
                 "dose_time": "", "due_at": _iso(now), "status": "sent", "sent_at": _iso(now)}  # fmt: skip
        store.add_reminder_message(asked)
        return _question(words, course, asked)

    if key == "stop":
        return [ask("stop")]  # asked once more, so a stray tap does not end the reminders
    said = Reply("note", _fill(words, words.replies[key], course), {"emergency": True} if key == "reacted" else {})
    if kind == "stop":
        if key == "confirm" and course["status"] == "stopped":
            return [Reply("note", words.already)]
        if key == "confirm":
            _family_stops(store, words, calls, course, now)
    elif key == "reacted":
        _reaction(store, words, calls, course, message, now)
    elif kind == "daily" or (
        # Dose reminders only: the question about a reaction follows the day's last dose.
        kind == "dose" and course["reminder"] == "dose" and message["dose_time"] == course["times"][-1]
    ):
        return [said, ask("side")]
    return [said]


def _reaction(store: Any, words: Reminders, calls: plug.Calls, course: dict, message: dict, now: datetime) -> None:
    """A reaction stops the reminders (no one should be reminded to give it again), and is an urgent
    alert."""
    why = "reaction reported by the family"
    store.end_reminder_course(course["id"], by=why, at=_iso(now), note=why)
    by_ref = calls.has(course["programme"], "audit_names")
    store.add_alert(
        "medicine_reaction",
        "Reaction to a medicine reported" + (f": {course['name']}" if course["name"] else ""),
        level="bad",
        detail=f"{describe(words, course)}. {words.reaction_signs}. Family {words.reaction_told}; reminders stopped.",
        case_ref=course["case_ref"] if by_ref else course["case_number"],
        subject=course["subject"],
        sender_id=course["sender_id"],
        key=f"medicine_reaction:{message['id']}",
        programme=course["programme"],
    )
    _audit_family(store, calls, course, "medicine_reaction", course["medicine"], ": reminders stopped")


def _family_stops(store: Any, words: Reminders, calls: plug.Calls, course: dict, now: datetime) -> None:
    """The family stopped the reminders: the case shows it; no alert (staff see it there)."""
    store.end_reminder_course(course["id"], by="the family", at=_iso(now), note="stopped by the family")
    _audit_family(store, calls, course, "medicine_stopped_by_family", describe(words, course))


def _audit_family(store: Any, calls: plug.Calls, course: dict, action: str, words: str, more: str = "") -> None:
    store.audit(
        action,
        channel=course["channel"],
        sender_id=course["sender_id"],
        subject=course["subject"],
        detail=f"{_named(calls, course)} {{words}}{more}",
        words=words,
    )


def exchange(course: Mapping[str, Any], said: str | None, replies: list[Reply]) -> Exchange:
    """A medicine exchange for the conversation log, kept under the medicine's own case (not one the
    family is on now), each part marked as the medicine's."""
    mark = {"medicine": course["id"]}
    return Exchange(said, tuple(replies), case=course["case_ref"], fields=mark if said is not None else {},
                    sent_fields=mark, attach=False)  # fmt: skip
