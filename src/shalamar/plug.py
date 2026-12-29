"""How a chatbot plugs into the shared number, and how the platform loads the ones listed.

A chatbot is a module named in the CHATBOTS setting (comma-separated). It gives:

- `DESCRIPTION`: a `Description`, everything the platform says or shows about it (the menu, the
  staff pages), so the platform holds none of it;
- `make(data_dir)`: the chatbot itself, a `router.Bot`, keeping any files of its own in data_dir;
  or `make(data_dir, platform)`, given the platform's store too, for a chatbot that keeps its tables
  in the platform's database file on its connection (the paediatric chatbot).

Each listed chatbot is imported, built and checked on its own. One that fails (it cannot be
imported, `make` raises, its description is incomplete, it does not fit `Bot`) is left out and
the reason kept, so the others start; the router alerts staff (src/shalamar/router.py).

The paediatric chatbot is one of them (bots/paediatrics: shalamar_paediatrics.bot). The platform
names none: the app lists them (CHATBOTS).
"""

from __future__ import annotations

import importlib
import inspect
import logging
import re
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path
from typing import Any, Literal, cast, get_args

from shalamar import items, languages, permissions, translation

log = logging.getLogger("shalamar.plug")

PATIENT_ARG = "923000000000"  # only to try each method's arguments
# What an outcome can be shown in, most urgent first. Red is an emergency, and only that: the staff
# pages count it, keep it under "Needs attention" and list it first. The only list of them here; how
# each looks is in frontend/src/features/cases/colours.ts (docs/developer-guide.md, "Its results", says how to add one).
Colour = Literal["red", "orange", "yellow", "green", "blue"]
OUTCOME_COLOURS: tuple[str, ...] = get_args(Colour)
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_PREFIX = re.compile(r"^[A-Z]{1,3}$")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_SOURCE_ID = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


# The hooks of a chatbot that keeps the people registered for it itself (src/shalamar/registering.py).
PEOPLE_HOOKS = ("register_subject", "subjects", "edit_subject", "find_subjects")
FIELD_KINDS = ("text", "date", "mr", "choice")
# Where a chatbot's own part of the staff pages goes: a tab on its cases, or a page in the menu.
PART_PLACES = ("case", "menu")


@dataclass(frozen=True)
class Field:
    """One detail staff fill in about a person they register."""

    id: str  # lower-case letters, digits and _
    label: str  # what staff read
    kind: str = "text"  # one of FIELD_KINDS; "mr": an MR number, no two of the programme's people share it
    required: bool = True
    options: tuple[str, ...] = ()  # for "choice"


@dataclass(frozen=True)
class Registers:
    """Who a chatbot's codes are for, for the Patient Registry: the platform draws the form from it.
    No `fields`: one code for the number, with nothing to fill in. Otherwise `name` is one of them,
    as text and required: it is what staff call the person by."""

    one: str = "patient"  # what staff call one of them, and many
    many: str = "patients"
    several: bool = False  # more than one on a number
    fields: tuple[Field, ...] = (Field("name", "Name"),)
    # What staff read to the family before ticking that they agree: in English, then in each other
    # language, in the order of languages/languages.yaml ("" where it is not agreed). None: the tick alone.
    ask_first: tuple[str, ...] = ("", "")
    # The longer sheet read out before it, if its study has one: each point's heading and words, as lines
    # of its catalogue, shown in every language that has them all.
    sheet: tuple[tuple[str, str], ...] = ()
    # The line under the hospital's name on the slip they are given with the code: in English, then in
    # each other language, in the order of languages/languages.yaml ("" where it is not agreed). None:
    # the chatbot's name.
    slip_line: tuple[str, ...] = ("", "")


@dataclass(frozen=True)
class Part:
    """A chatbot's own part of the staff pages: a tab on its cases (`where="case"`: a graph of
    someone's readings) or a page of its own in the account menu (`where="menu"`). What it looks like
    is the chatbot's own, in frontend/src/bots/<programme>/; what it shows comes from its `staff_part`
    hook, and what staff do on it goes to its `staff_act` hook, both only through the platform, which
    first checks who is asking (src/shalamar/api_v2.py). A chatbot never adds an address of its own for it."""

    id: str  # lower-case letters, digits and _ ("readings")
    title: str  # its tab's or its page's name, as staff read it (at most 40 characters)
    where: str = "case"
    needs: str = "view_cases"  # what an account must be allowed to do to see it (permissions.PERMISSIONS)
    acts: str = ""  # ...and to do something on it; "": nothing can be done on it, only read


@dataclass(frozen=True)
class Outcome:
    """One result a chatbot's cases can come to."""

    id: str  # lower-case letters, digits and _ ("see_today"): what its hooks give for a case
    label: str  # as staff read it ("Seen today"), at most 40 characters
    colour: str  # one of OUTCOME_COLOURS; two may share one
    told: str = ""  # what the family is told, in one line for staff: the Help page shows it


@dataclass(frozen=True)
class Source:
    """A document a chatbot's rules come from: a guideline, a hospital's own protocol. Staff open its
    file, if it has one, at the page a rule names (src/shalamar/sources.py)."""

    id: str  # lower-case letters, digits, _ and - ("imnci-2019")
    name: str  # as staff read it ("Pakistan IMNCI chart booklet (2019)")
    file: Path | None = None  # a PDF, in the chatbot's own folder


@dataclass(frozen=True)
class Rule:
    """One rule that uses a question's answer, and where it is written."""

    name: str
    outcome: str = ""  # the id of one of its outcomes, or "" for a rule that decides none
    source: str = ""  # the id of one of its sources
    page: int | None = None  # the page of the source's file
    where: str = ""  # the place in words ("Table 3, page 12"); "": the source's name


@dataclass(frozen=True)
class Question:
    """Where one of a chatbot's questions comes from: what staff read behind the "?" beside it."""

    text: str
    records: str = ""  # what its answer records, in a few words
    who: str = ""  # who can answer it, or how
    rules: tuple[Rule, ...] = ()


@dataclass(frozen=True)
class Result:
    """One result an area of the path can reach, and where its rule is written."""

    label: str  # in plain words
    outcome: str  # the id of one of its outcomes
    source: str = ""  # as a Rule's
    page: int | None = None
    where: str = ""
    term: str = ""  # its clinical name, where staff know it by one


@dataclass(frozen=True)
class Area:
    """One part of what a chatbot asks: a column of the chart on a case's Path tab, its questions in the
    order they are asked, then the results they can reach (src/shalamar/chart.py)."""

    title: str
    questions: tuple[str, ...]  # ids in its Description.questions, each in one area only
    results: Mapping[str, Result] = dataclass_field(default_factory=dict)  # by an id of the chatbot's own
    gated: bool = False  # one question decides whether those after it are asked: the first, or
    gate_at: int = 0  # the one with this many before it, which are asked whatever its answer


# The buttons under each of a reminder's questions, by what it asks; "stop" asks the stop question.
_REMINDER_BUTTONS = {
    "dose": ("given", "missed", "stop"),
    "daily": ("all", "some", "stopped"),
    "side": ("reacted", "not_reacted", "stop"),
    "stop": ("confirm", "keep"),
}


@dataclass(frozen=True)
class Reminders:
    """A chatbot's medicine reminders (src/shalamar/medicine.py): with it, a doctor may add a medicine
    on any of its cases, and the platform sends the reminders and records the answers. Every line is
    the chatbot's own, agreed by its doctors, and every one is needed: the platform has no wording to
    fall back on. What to do about a missed dose, above all, differs between medicines.

    A line may have {name} (the patient), {medicine} (as the doctor wrote it), {days}, {start}, {end},
    {times} and {doctor}; `dose` also {time}, and `daily` also {day}. The buttons are by what each
    means: `dose_buttons` given, missed, stop; `daily_buttons` all, some, stopped; `side_buttons`
    reacted, not_reacted, stop; `stop_buttons` confirm, keep. `replies` has what is said after each of
    those but "stop", which asks `stop_question`."""

    started: str  # what was prescribed, as the reminders start
    how: Mapping[str, str]  # how they will be reminded: "dose", "daily", "both"
    remember_heading: str
    remember: tuple[str, ...]  # what to do about a missed dose among them
    dose: str  # at each dose time: has it been given?
    dose_buttons: Mapping[str, str]
    daily: str  # once a day, after the last dose: were all of them given?
    daily_buttons: Mapping[str, str]
    side: str  # after the day's last answer: any reaction?
    side_buttons: Mapping[str, str]
    stop_question: str
    stop_buttons: Mapping[str, str]
    replies: Mapping[str, str]
    already: str  # a button tapped again
    stopped_by_doctor: str
    # What staff read when a reaction is reported (an urgent alert, and on the case): what was asked
    # about ("Rash, or difficulty breathing"), and what the family was "told to ..." do.
    reaction_signs: str
    reaction_told: str
    food: Mapping[str, str]  # "before" and "after", as they follow the dose
    # The dose times filled in for the doctor, by how many a day, from 1 to the most it allows.
    times: Mapping[int, tuple[str, ...]]
    max_days: int  # the longest course
    late_hours: float = 2  # one that could not go out this long after its time is not sent
    daily_after_minutes: int = 60  # after the day's last dose

    @property
    def max_per_day(self) -> int:
        return max(self.times)

    @property
    def names_patient(self) -> bool:
        said = (self.started, *self.how.values(), *self.remember, *self.replies.values(), self.stopped_by_doctor)
        return any("{name}" in x for x in (*said, *(self.question(k) for k in _REMINDER_BUTTONS)))

    def question(self, kind: str) -> str:
        return {"dose": self.dose, "daily": self.daily, "side": self.side, "stop": self.stop_question}[kind]

    def buttons(self, kind: str) -> Mapping[str, str]:
        return {
            "dose": self.dose_buttons,
            "daily": self.daily_buttons,
            "side": self.side_buttons,
            "stop": self.stop_buttons,
        }[kind]


# The columns of the case data that the platform fills in, from what doctors enter (src/shalamar/study.py).
STUDY_DOCTOR = ("doctor_result", "doctor_findings", "hospital_outcome")


@dataclass(frozen=True)
class Study:
    """A chatbot's research study (src/shalamar/study.py): with it, doctors enter their own triage and
    findings on its cases, and administrators may download its de-identified case data. **Declare it
    only once the study has its own ethics approval;** without it, neither is there."""

    # What its `study_rows` gives for each case, in the file's order. The platform's own (STUDY_DOCTOR)
    # may be named among them, for where they go; otherwise they come last.
    columns: tuple[str, ...]
    # What a doctor may say happened at the hospital, by the word kept in the file.
    hospital: Mapping[str, str] = dataclass_field(default_factory=dict)
    # How an outcome is written in the file, by its id, where that is not the id itself.
    written: Mapping[str, str] = dataclass_field(default_factory=dict)


class Refused(Exception):
    """Raised by a chatbot's `staff_act`: not done, and why, in words for the staff member."""


@dataclass(frozen=True)
class Description:
    """What the platform says and shows about one chatbot. Every line is the chatbot's own words."""

    programme: str  # its id: lower-case letters, digits and _ ("paediatrics")
    name: str  # what staff read
    menu_line: str  # its line on the menu
    button: str  # its menu button (at most 20 characters)
    pick_words: frozenset[str]  # what picks it from the menu besides its number and its button
    register_line: str  # what a number not registered for it is told when it picks it
    case_prefix: str  # its case numbers: P-0001
    # What a family agrees to before using it, asked by the platform the first time a number uses it
    # (src/shalamar/signup.py): the question, its two buttons, the thanks once they are signed up, and
    # what a family that does not agree is told (nothing more is asked).
    consent: str
    consent_agree: str
    consent_decline: str
    consent_thanks: str
    consent_declined: str
    time_limit: float = 20.0  # seconds it may take over one message
    # Its research study, optional: asked after `consent` is agreed, with its two buttons and what a
    # family that says no is told. Either answer carries on; only a yes puts the family's cases in
    # the study export (src/shalamar/study.py). "": no study question.
    study_question: str = ""
    study_yes: str = ""
    study_no: str = ""
    study_declined: str = ""
    # Its greeting, above the language question the first time that is asked: sent as it is, since the
    # family has not chosen a language yet. "": the question alone.
    welcome: str = ""
    # For its cases on the staff pages (src/shalamar/cases.py), all optional: every result a case can
    # come to, as many as it has, most urgent first; what a family is told when staff stop the chatbot
    # for them, and when it answers them again; and the agreed messages staff may send
    # ({"id", "label", "text"}). Without the lines, staff cannot stop it for a family. A stopped family is
    # told only `stopped_line`, so it must say to call 1122 in an emergency.
    outcomes: tuple[Outcome, ...] = ()
    stopped_line: str = ""
    resumed_line: str = ""
    # What a family is told while the chatbot is paused for everyone. Without it, the platform's own
    # "not available" line; it too must say to call 1122.
    paused_line: str = ""
    staff_messages: tuple[Mapping[str, str], ...] = ()
    # Its own words and recordings, a folder for each language (src/shalamar/languages.py), read with
    # the platform's; and its own pictures and clips, found by name (src/shalamar/media.py).
    languages: Path | None = None
    media: Path | None = None
    # Its case list's own words, declared once and checked when it is loaded; the platform writes
    # every word of the list from these and the values a case gives (src/shalamar/cases.py): what
    # a case's steps are called, one and many ("answer", "answers"), and why a person should look
    # at a case now, by id ({"cannot_go": "Emergency: family can't get there, phone them"}).
    steps_word: tuple[str, str] = ("", "")
    attention_reasons: Mapping[str, str] = dataclass_field(default_factory=dict)
    # Who staff register for it in the Patient Registry. None: one code for the number, with nothing
    # to fill in, as with no `fields`. A chatbot that keeps its own people gives four optional hooks
    # (src/shalamar/registering.py); otherwise the platform keeps them (store/people.py).
    registers: Registers | None = None
    # Its own parts of the staff pages, drawn from its own folder (`Part`).
    parts: tuple[Part, ...] = ()
    # Where its rules are written, and where each question comes from, by the id an item carries when
    # it asks it (items.Item, `question`): the "?" beside a question on its case page.
    sources: tuple[Source, ...] = ()
    questions: Mapping[str, Question] = dataclass_field(default_factory=dict)
    # Everything it can ask and conclude, in order: with it, each case has a Path tab, its own route
    # drawn over the whole.
    path: tuple[Area, ...] = ()
    # What a check-in can come to, if not its `outcomes` in the same words ("Improving").
    checkin_results: tuple[Outcome, ...] = ()
    # Its medicine reminders, for a doctor to add on its cases. None: it has none.
    reminders: Reminders | None = None
    # Its research study, once approved. None: no doctor's findings and no case data.
    study: Study | None = None


@dataclass(frozen=True)
class Exchange:
    """One exchange with a family, for the platform to keep in the conversation log
    (src/shalamar/chatlog.py). A chatbot gives these with its answer (`Answer`); without them the
    platform keeps what came in and what it answered.

    `text`: what the family sent, None when nothing came in (a reminder, a greeting); `typed`
    when it is their own words (not kept before they agree to the consent), not a note of the
    chatbot's ("(chose ... from the menu)"). `replies`: what they were sent. `case`: the case it
    goes under (its own id), None for none. `fields`: kept with what came in; `sent_fields`: with
    each thing sent. `as_seen`: recorded in the family's language, as it went. `attach`: what was
    kept earlier under no case joins `case`."""

    text: str | None
    replies: tuple = ()
    case: str | None = None
    typed: bool = True
    fields: Mapping[str, Any] = dataclass_field(default_factory=dict)
    sent_fields: Mapping[str, Any] = dataclass_field(default_factory=dict)
    as_seen: bool = True
    attach: bool = True


@dataclass(frozen=True)
class Answer:
    """A chatbot's answer with what to keep of it: `replies` (its items, or the platform's
    `Reply` objects in its `reply_items` layout) and `kept` (the exchanges to keep, in order;
    none at all is a choice)."""

    replies: tuple
    kept: tuple[Exchange, ...] = ()


# A case list's own words: plain words and a little punctuation, no digits (a number, a name in
# full or a reading cannot be written in them unnoticed).
_PLAIN = re.compile(r"^[A-Za-z][A-Za-z ,:'’-]*$")
_REASON_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
REASON_MAX = 60


def description_problem(d: object) -> str | None:
    """Why this description cannot be used, or None."""
    if not isinstance(d, Description):
        return f"DESCRIPTION is a {type(d).__name__}, not a plug.Description"
    if not _ID.match(d.programme):
        return f"programme {d.programme!r} must be lower-case letters, digits and _"
    for field in (
        "name",
        "menu_line",
        "button",
        "register_line",
        "consent",
        "consent_agree",
        "consent_decline",
        "consent_thanks",
        "consent_declined",
    ):
        if not str(getattr(d, field) or "").strip():
            return f"{field} is empty"
    if d.study_question and not all(
        str(getattr(d, f) or "").strip() for f in ("study_yes", "study_no", "study_declined")
    ):
        return "study needs study_yes, study_no and study_declined"
    # WhatsApp's limits for where each line is shown (src/shalamar/items.py), in English and, as
    # sent, in every language: words are never cut, so a description that does not fit is refused here.
    shown_as = {
        "button": items.BUTTON_MAX,  # a menu button, and a menu list row's title within 24
        "menu_line": items.DESCRIPTION_MAX,  # the line under its row in a menu list
        "consent_agree": items.BUTTON_MAX,
        "consent_decline": items.BUTTON_MAX,
        "consent": items.BUTTONS_BODY_MAX,
        "study_yes": items.BUTTON_MAX,
        "study_no": items.BUTTON_MAX,
        "study_question": items.BUTTONS_BODY_MAX,
        "study_declined": items.TEXT_MAX,
        "welcome": 200,  # above the language question, in one message with it
        "register_line": items.TEXT_MAX,
        "consent_thanks": items.TEXT_MAX,
        "consent_declined": items.TEXT_MAX,
        "stopped_line": items.TEXT_MAX,
        "paused_line": items.TEXT_MAX,
        "resumed_line": items.TEXT_MAX,
    }
    for field, most in shown_as.items():
        words = str(getattr(d, field))
        for size in (
            len(words),
            *(len(translation.right_to_left(translation.say(words, code))) for code in languages.others()),
        ):
            if size > most:
                return f"{field} {words[:40]!r}… is longer than WhatsApp's {most} characters ({size})"
    for m in d.staff_messages:
        if not all(str(m.get(k) or "").strip() for k in ("id", "label", "text")):
            return "staff_messages: each needs an id, a label and a text"
    if bool(d.stopped_line.strip()) != bool(d.resumed_line.strip()):
        return "stopped_line and resumed_line go together"
    if d.stopped_line.strip() and "1122" not in d.stopped_line:
        return "stopped_line must say to call 1122 in an emergency: it is all a stopped family is told"
    if d.paused_line.strip() and "1122" not in d.paused_line:
        return "paused_line must say to call 1122 in an emergency: it is all a family is told during a pause"
    if not _PREFIX.match(d.case_prefix):
        return f"case_prefix {d.case_prefix!r} must be 1 to 3 capital letters"
    if d.languages is not None and not d.languages.is_dir():
        return f"languages: there is no folder {d.languages}"
    if not d.time_limit > 0:
        return "time_limit must be more than 0 seconds"
    one, many = d.steps_word
    if bool(one) != bool(many) or any(w and (len(w) > 20 or not _PLAIN.match(w)) for w in (one, many)):
        return "steps_word: one and many, each 1 to 20 letters, or neither"
    for key, words in dict(d.attention_reasons).items():
        if not _REASON_ID.match(str(key)):
            return f"attention_reasons: {key!r} must be lower-case letters, digits and _"
        if not 1 <= len(str(words)) <= REASON_MAX or not _PLAIN.match(str(words)):
            return f"attention_reasons: {key!r} must be 1 to {REASON_MAX} characters of plain words, no digits"
    return (
        outcomes_problem(d.outcomes)
        or outcomes_problem(d.checkin_results, "checkin_results")
        or parts_problem(d.parts)
        or sources_problem(d)
        or path_problem(d)
        or registers_problem(d.registers)
        or reminders_problem(d.reminders)
        or study_problem(d)
    )


def outcomes_problem(outcomes: Iterable[Outcome], field: str = "outcomes") -> str | None:
    """Why the results a chatbot declares cannot be used, or None."""
    seen: list[Outcome] = []
    for o in outcomes:
        if not isinstance(o, Outcome) or not _REASON_ID.match(o.id):
            return f"{field}: {getattr(o, 'id', o)!r} must be a plug.Outcome, its id lower-case letters, digits and _"
        if any(s.id == o.id or s.label == o.label for s in seen):
            return f"{field}: {o.id!r} is there twice, or its label is"
        if not 1 <= len(o.label.strip()) <= 40:
            return f"{field}: the label of {o.id!r} must be 1 to 40 characters"
        if o.colour not in OUTCOME_COLOURS:
            return f"{field}: the colour of {o.id!r} is not one of {', '.join(OUTCOME_COLOURS)}"
        if seen and OUTCOME_COLOURS.index(o.colour) < OUTCOME_COLOURS.index(seen[-1].colour):
            return f"{field}: {o.id!r} is {o.colour}, after a {seen[-1].colour} one: the most urgent goes first"
        seen.append(o)
    return None


# What fills a reminder's line, as long as each can be (medicine.MAX_TEXT), to check it fits WhatsApp.
_COURSE = {"name": "N" * 40, "medicine": "M" * 200, "days": 30, "start": "28 Dec", "end": "28 Dec",
           "times": "12:00 pm, " * 6, "doctor": "D" * 80}  # fmt: skip


def reminders_problem(r: Reminders | None) -> str | None:
    """Why a chatbot's medicine reminders cannot be used, or None."""
    if r is None:
        return None
    if not isinstance(cast(object, r), Reminders):
        return "reminders must be a plug.Reminders"
    keyed: dict[str, tuple[Mapping[str, str], Iterable[str]]] = {
        "how": (r.how, ("dose", "daily", "both")),
        "food": (r.food, ("before", "after")),
        "replies": (r.replies, [k for keys in _REMINDER_BUTTONS.values() for k in keys if k != "stop"]),
        **{f"{kind}_buttons": (r.buttons(kind), keys) for kind, keys in _REMINDER_BUTTONS.items()},
    }
    for field, (given, keys) in keyed.items():
        if set(given) != set(keys):
            return f"reminders: {field} needs exactly {', '.join(keys)}"
    if not r.remember:
        return "reminders: remember is empty"
    plain = {
        f: getattr(r, f)
        for f in ("remember_heading", "already", "reaction_signs", "reaction_told", "started", "stopped_by_doctor")
    }
    lines = {**plain, **{f"remember {i}": x for i, x in enumerate(r.remember, 1)}}
    lines |= {f"{f} {k}": given[k] for f, (given, keys) in keyed.items() for k in keys}
    lines |= {kind: r.question(kind) for kind in _REMINDER_BUTTONS}
    for field, words in lines.items():
        if not str(words).strip():
            return f"reminders: {field} is empty"
        question = field in _REMINDER_BUTTONS
        most = items.BUTTON_MAX if "buttons" in field else items.BUTTONS_BODY_MAX if question else items.TEXT_MAX
        more: dict[str, Any] = {"time": "12:00 pm"} if field == "dose" else {"day": 30} if field == "daily" else {}
        try:
            filled = str(words) if "buttons" in field else str(words).format(**_COURSE, **more)
        except (KeyError, IndexError, ValueError) as exc:
            return f"reminders: {field} has a blank the platform cannot fill: {exc}"
        for size in (
            len(filled),
            *(len(translation.right_to_left(translation.say(filled, code))) for code in languages.others()),
        ):
            if size > most:
                return f"reminders: {field} is longer than WhatsApp's {most} characters ({size})"
    if sorted(r.times) != list(range(1, len(r.times) + 1)) or not r.times:
        return "reminders: times needs the dose times for 1 a day, 2 a day and so on, to the most it allows"
    for n, at in r.times.items():
        if len(at) != n or list(at) != sorted(set(at)) or not all(_HHMM.match(t) for t in at):
            return f"reminders: times for {n} a day must be {n}, like 08:00, in order"
    if not (r.max_days >= 1 and r.late_hours > 0 and r.daily_after_minutes >= 0):
        return "reminders: max_days, late_hours and daily_after_minutes must be more than 0"
    return None


def study_problem(d: Description) -> str | None:
    """Why a chatbot's study cannot be used, or None."""
    s = d.study
    if s is None:
        return None
    if not isinstance(cast(object, s), Study):
        return "study must be a plug.Study"
    if not d.outcomes:
        return "study: needs outcomes, for a doctor to choose from"
    names = [*s.columns, *s.hospital, *s.written.values()]
    if bad := next((n for n in names if not _REASON_ID.match(str(n))), None):
        return f"study: {bad!r} must be lower-case letters, digits and _"
    if len(set(s.columns)) != len(s.columns) or {"study_code", "check_number"} & set(s.columns):
        return "study: a column is there twice, or is one the platform always writes"
    if any(not 1 <= len(str(label).strip()) <= 40 for label in s.hospital.values()):
        return "study: each hospital outcome's label must be 1 to 40 characters"
    ids = {o.id for o in d.outcomes}
    if not set(s.written) <= ids or len({s.written.get(i, i) for i in ids}) != len(ids):
        return "study: written must give its outcomes, each a word of its own"
    return None


def sources_problem(d: Description) -> str | None:
    """Why a chatbot's sources, or its questions' rules, cannot be used, or None."""
    ids = set()
    for s in d.sources:
        if not isinstance(s, Source) or not _SOURCE_ID.match(s.id):
            return f"sources: {getattr(s, 'id', s)!r} must be a plug.Source, its id lower-case letters, digits, _ and -"
        if s.id in ids:
            return f"sources: {s.id!r} is there twice"
        ids.add(s.id)
        if not s.name.strip():
            return f"sources: {s.id!r} has no name"
        if s.file is not None and (s.file.suffix.lower() != ".pdf" or not s.file.is_file()):
            return f"sources: {s.id!r} needs a PDF that is there, not {s.file}"
    for key, q in dict(d.questions).items():
        if not isinstance(q, Question) or not q.text.strip():
            return f"questions: {key!r} must be a plug.Question with its text"
        for r in q.rules:
            if not isinstance(r, Rule) or not r.name.strip():
                return f"questions: each rule of {key!r} must be a plug.Rule with a name"
            if r.outcome not in ("", *(o.id for o in d.outcomes)):
                return f"questions: {r.outcome!r}, in {key!r}, is not one of its outcomes"
            if r.source not in ("", *ids):
                return f"questions: {r.source!r}, in {key!r}, is not one of its sources"
    return None


def path_problem(d: Description) -> str | None:
    """Why a chatbot's path cannot be drawn, or None."""
    asked: set[str] = set()
    reached: set[str] = set()
    for area in d.path:
        if not isinstance(area, Area) or not area.title.strip() or not area.questions:
            return "path: each must be a plug.Area with a title and at least one question"
        if not 0 <= area.gate_at < len(area.questions):
            return f"path: gate_at, in {area.title!r}, is not the place of one of its questions"
        for q in area.questions:
            if q not in d.questions:
                return f"path: {q!r}, in {area.title!r}, is not one of its questions"
            if q in asked:
                return f"path: {q!r} is there twice"
            asked.add(q)
        for key, r in dict(area.results).items():
            if key in reached:
                return f"path: the result {key!r} is there twice"
            reached.add(key)
            if not isinstance(r, Result) or not r.label.strip():
                return f"path: {key!r} must be a plug.Result with a label"
            if all(o.id != r.outcome for o in d.outcomes):
                return f"path: {r.outcome!r}, in {key!r}, is not one of its outcomes"
            if r.source and all(s.id != r.source for s in d.sources):
                return f"path: {r.source!r}, in {key!r}, is not one of its sources"
    return None


def parts_problem(parts: Iterable[Part]) -> str | None:
    """Why a chatbot's own parts of the staff pages cannot be used, or None."""
    seen = set()
    for part in parts:
        if not isinstance(part, Part) or not _REASON_ID.match(part.id):
            return f"parts: {getattr(part, 'id', part)!r} must be a plug.Part, its id lower-case letters, digits and _"
        if part.id in seen:
            return f"parts: {part.id!r} is there twice"
        seen.add(part.id)
        if not 1 <= len(part.title.strip()) <= 40:
            return f"parts: the title of {part.id!r} must be 1 to 40 characters"
        if part.where not in PART_PLACES:
            return f"parts: {part.id!r} goes on one of {', '.join(PART_PLACES)}, not {part.where!r}"
        for permission in filter(None, (part.needs, part.acts)):
            if permission not in permissions.PERMISSIONS:
                return f"parts: {part.id!r} names a permission that does not exist: {permission!r}"
        if not part.needs:
            return f"parts: {part.id!r} must say what an account needs to see it"
    return None


def registers_problem(r: Registers | None) -> str | None:
    """Why who a chatbot registers cannot be used, or None."""
    if r is None:
        return None
    if any(len(w) > 20 or not _PLAIN.match(w) for w in (r.one, r.many)):
        return "registers: one and many, each 1 to 20 letters"
    if r.several and not r.fields:
        return "registers: several on a number needs fields to tell them apart"
    if any(len(w) > 600 for w in r.ask_first) or any(len(w) > 60 for w in r.slip_line):
        return "registers: ask_first is at most 600 characters, slip_line 60"
    if any(not 1 <= len(heading) <= 100 or not 1 <= len(text) <= 1000 for heading, text in r.sheet):
        return "registers: each point of the sheet needs a heading of at most 100 characters and words of at most 1000"
    ids = [f.id for f in r.fields]
    if len(set(ids)) < len(ids):
        return "registers: a field is there twice"
    for f in r.fields:
        if not _REASON_ID.match(f.id):
            return f"registers: field {f.id!r} must be lower-case letters, digits and _"
        if not 1 <= len(f.label.strip()) <= 40:
            return f"registers: the label of field {f.id!r} must be 1 to 40 characters"
        if f.kind not in FIELD_KINDS:
            return f"registers: the kind of field {f.id!r} is not one of {', '.join(FIELD_KINDS)}"
        if (f.kind == "choice") != bool(f.options) or not all(str(o).strip() for o in f.options):
            return f"registers: field {f.id!r}: a choice needs options, and only a choice has them"
    if r.fields and not any(f.id == "name" and f.kind == "text" and f.required for f in r.fields):
        return "registers: the fields need a required text field called name"
    return None


def bot_problem(bot: object, description: Description | None = None) -> str | None:
    """Why this chatbot does not fit `router.Bot`, or None: handle, open and finished, taking the
    router's arguments."""
    calls = {
        "handle": ((PATIENT_ARG, "text"), {"message_id": None}),
        "open": ((PATIENT_ARG,), {}),
        "finished": ((PATIENT_ARG,), {}),
    }
    for method, (args, kwargs) in calls.items():
        call = getattr(bot, method, None)
        if not callable(call):
            return f"it has no {method}()"
        try:
            inspect.signature(call).bind(*args, **kwargs)
        except TypeError as exc:
            return f"its {method}() does not take the router's arguments: {exc}"
        except ValueError:
            continue  # no signature to read (a builtin): left to the contract test
    if problem := _parts_unanswered(bot, description):
        return problem
    own = [h for h in PEOPLE_HOOKS if callable(getattr(bot, h, None))]
    if own and len(own) < len(PEOPLE_HOOKS):
        return (
            f"a chatbot that keeps its own people needs all of {', '.join(PEOPLE_HOOKS)}: it has only {', '.join(own)}"
        )
    return None


def _parts_unanswered(bot: object, description: Description | None) -> str | None:
    """Its own parts of the staff pages with no hook to answer for them, or None."""
    parts = description.parts if description else ()
    if parts and not callable(getattr(bot, "staff_part", None)):
        return "it declares parts of the staff pages, and has no staff_part() to fill them"
    if any(p.acts for p in parts) and not callable(getattr(bot, "staff_act", None)):
        return "it declares a part staff can do something on, and has no staff_act()"
    return None


def listed(setting: str) -> list[str]:
    """The modules a CHATBOTS setting names, in its order."""
    return [m.strip() for m in (setting or "").split(",") if m.strip()]


@dataclass(frozen=True)
class Loaded:
    module: str
    description: Description
    bot: Any


@dataclass(frozen=True)
class LeftOut:
    """A listed chatbot that could not be used, and why (its description, if that much was read)."""

    module: str
    problem: str
    description: Description | None = None


def _picked_by(d: Description) -> set[str]:
    """What a family may type or tap to pick this chatbot from the menu, in every language."""
    words = [translation.say(d.button, code) for code in ("en", *languages.others())]
    return {" ".join(w.lower().split()) for w in [*words, *d.pick_words]}


def _same_as(d: Description, others: Iterable[Description]) -> str | None:
    """What would confuse this chatbot with one already on the number, or None: the name staff read,
    or a button or word that picks it from the menu (WhatsApp refuses two buttons with one title)."""
    for other in others:
        if d.name.strip().lower() == other.name.strip().lower():
            return f"name {d.name!r} is already another chatbot's"
        if both := sorted(_picked_by(d) & _picked_by(other)):
            return f"menu word {both[0]!r} already picks the {other.name} chatbot"
    return None


def _describe(
    module: str, taken: Iterable[str], prefixes: Iterable[str] = (), others: Iterable[Description] = ()
) -> tuple[Any, Description]:
    """`taken`: programmes already on the number; `prefixes`: their case prefixes (a case number
    names one case, so no two chatbots share a prefix); `others`: the chatbots loaded before it."""
    found = importlib.import_module(module)
    d = getattr(found, "DESCRIPTION", None)
    if problem := description_problem(d):
        raise ValueError(problem)
    d = cast(Description, d)
    if d.programme in taken:
        raise ValueError(f"programme {d.programme!r} is already on the shared number")
    if d.case_prefix in prefixes:
        raise ValueError(f"case prefix {d.case_prefix!r} is already another chatbot's")
    if problem := _same_as(d, others):
        raise ValueError(problem)
    return found, d


def _takes_platform(make: Any) -> bool:
    try:
        return "platform" in inspect.signature(make).parameters
    except (TypeError, ValueError):
        return False


def _left(module: str, exc: Exception, d: Description | None = None) -> LeftOut:
    out = LeftOut(module, f"{type(exc).__name__}: {exc}", d)
    log.error("a chatbot was left out", extra={"bot": module, "problem": out.problem})
    return out


def declared(modules: list[str]) -> list[Description]:
    """What the listed chatbots declare, as they declare it, not yet checked: for what checking a
    description itself needs (their Urdu, to measure a line as sent: src/shalamar/translation.py). One that
    cannot be imported is skipped here; `descriptions` and `load` report it."""
    out = []
    for module in modules:
        try:
            d = getattr(importlib.import_module(module), "DESCRIPTION", None)
        except Exception:  # noqa: S112 - reported where it is loaded
            continue
        if isinstance(d, Description):
            out.append(d)
    return out


def descriptions(
    modules: list[str], taken: Iterable[str] = (), taken_prefixes: Iterable[str] = ()
) -> tuple[list[Description], list[LeftOut]]:
    """The listed chatbots' descriptions, each read on its own, without building the chatbots (the
    staff pages need only these); and each one that could not be read."""
    out: list[Description] = []
    left: list[LeftOut] = []
    seen, prefixes = set(taken), set(taken_prefixes)
    for module in modules:
        try:
            _, d = _describe(module, seen, prefixes, out)
        except Exception as exc:  # an import can fail any way at all: one chatbot never stops the rest
            left.append(_left(module, exc))
            continue
        seen.add(d.programme)
        prefixes.add(d.case_prefix)
        out.append(d)
    return out, left


def load(
    modules: list[str],
    data_dir: Path,
    taken: Iterable[str] = (),
    taken_prefixes: Iterable[str] = (),
    *,
    platform: Any = None,
) -> tuple[list[Loaded], list[LeftOut]]:
    """The listed chatbots, each imported, built and checked on its own; and each one that failed.
    `taken`: programmes already on the number; `platform`: the platform's store, for a chatbot whose
    `make` takes it."""
    out: list[Loaded] = []
    left: list[LeftOut] = []
    seen, prefixes = set(taken), set(taken_prefixes)
    for module in modules:
        d: Description | None = None
        try:
            found, d = _describe(module, seen, prefixes, [one.description for one in out])
            bot = found.make(data_dir, platform=platform) if _takes_platform(found.make) else found.make(data_dir)
            if problem := bot_problem(bot, d):
                raise TypeError(problem)
        except Exception as exc:  # one chatbot never stops the rest
            left.append(_left(module, exc, d))
            continue
        seen.add(d.programme)
        prefixes.add(d.case_prefix)
        out.append(Loaded(module, d, bot))
    return out, left


class Calls:
    """The chatbots' optional hooks on the staff side (cases, case pages, alerts: src/shalamar/cases.py),
    each called on the chatbot's own threads within its own time limit, so one that is slow or fails
    never holds up a staff page or the others. What fails is logged and reported as such
    (`Calls.Failed`)."""

    class Failed(Exception):
        pass

    def __init__(self, loaded: Iterable[Loaded], threads: int = 2, left_out: Iterable[LeftOut] = ()) -> None:
        self.left_out = list(left_out)
        self.bots = {one.description.programme: one for one in loaded}
        self.no_cases: set[str] = set()  # those whose cases could not be listed last time (cases.py)
        self._pools = {p: ThreadPoolExecutor(max_workers=threads, thread_name_prefix=f"hooks-{p}") for p in self.bots}

    def has(self, programme: str, hook: str) -> bool:
        one = self.bots.get(programme)
        return one is not None and callable(getattr(one.bot, hook, None))

    def attribute(self, programme: str, name: str) -> Any:
        """A value a chatbot declares (its `case_model`), or None."""
        one = self.bots.get(programme)
        return getattr(one.bot, name, None) if one is not None else None

    def __call__(self, programme: str, hook: str, *args: Any) -> Any:
        one = self.bots[programme]
        call = getattr(one.bot, hook)
        waiting = self._pools[programme].submit(call, *args)
        try:
            return waiting.result(timeout=one.description.time_limit)
        except Refused:
            raise  # its answer, not a failure
        except Exception as exc:
            waiting.cancel()
            log.error("a chatbot hook failed", extra={"bot": programme, "hook": hook, "problem": repr(exc)})
            raise Calls.Failed(f"{one.description.name}: {hook} failed") from exc

    def each(self, programmes: Iterable[str], hook: str, within: float) -> dict[str, Any]:
        """The same hook of several chatbots, asked all at once: each has `within` seconds, or its
        own time limit if sooner, so waiting for one that hangs is waiting for all. One that fails or is
        slow is not in it."""
        waiting = {p: self._pools[p].submit(getattr(self.bots[p].bot, hook)) for p in programmes}
        started, out = time.monotonic(), {}
        for programme, one in waiting.items():
            limit = min(within, self.bots[programme].description.time_limit)
            try:
                out[programme] = one.result(timeout=max(0.0, started + limit - time.monotonic()))
            except Exception as exc:
                one.cancel()
                log.error("a chatbot hook failed", extra={"bot": programme, "hook": hook, "problem": repr(exc)})
        return out

    def forget(self, phones: list[str]) -> list[str]:
        """Tell each chatbot that keeps records of its own to remove these numbers' (its `forget`
        hook). The names of those whose records may still be there: the hook failed, or the chatbot
        could not be loaded."""
        left = [one.description.name if one.description else one.module for one in self.left_out]
        for programme, one in self.bots.items():
            if self.has(programme, "forget"):
                try:
                    self(programme, "forget", phones)
                except Calls.Failed:
                    left.append(one.description.name)
        return left
