"""Every programme's cases on the staff pages, in one shape.

A case is named by its case number ("P-0001"): the programme's prefix and its number, given once
and never reused (store.case_numbers). Links to a case use it; a link with a chatbot's own id for
the case (a paediatric check's id, as its alerts give) still opens it.

Every chatbot shows its cases through optional hooks (router.Bot), called on its own threads within
its own time limit (plug.Calls). The plain ones:

- `cases() -> list[dict]`: each case: `ref` (its own id), `patient` (the name, which the list
  shows as initials only), `started_at`, `state` ("open", "finished" or "stopped": left
  unfinished) and `outcome` (the id of one of its declared `outcomes`, or None), with the family as
  `phone` (their number) or `household` (theirs, the platform's id). Optional: `last_at` (else its latest
  message), `completed_at`, `subject_ref` (its id for who the case is about, so a family's cases
  about one person go together; never shown), `age_months` (shown beside them: "7 mo", "3 yr"),
  `steps` (how many: "8 answers", in its declared `steps_word`), `attention` (why a person should
  look now: one of its declared `attention_reasons`, by id), `not_covered` (it could give no
  outcome for what the family has) and `differs_today` (the outcome its rules would give today,
  only where it differs). Nothing else: a case with any other key, or a value of the wrong kind,
  is left out of the list and logged.
- `case(ref) -> dict`: one case: the same, plus `sections` (each `{"heading", "lines"}`: what it
  decided and why, in its own words). The page's conversation is the platform's own log of the
  case, for a chatbot that says which case a family is on (`case_of`); for one that does not, its
  `conversation` (each `{"who": "family" | "chatbot" | "staff", "text", "at"}`).
  Optional: `answered` and `found`, its route over its chart (src/shalamar/chart.py); `checkins`, each time it checks back on the family (`status`: one of CHECKIN_STATES,
  `due_at`, `sent_at`, `answered_at`, `outcome`, `note` and `answers`: `{"question", "answer"}`);
  `reasons`, why it came to its outcome, and `cautious`, what it only treated as possible (each
  `{"title", "text", "outcome", "source", "page", "where"}`); `about`, a few words each beside the patient
  ("vaccines up to date"); `mr`; `told`, the outcome in fuller words than its label; and `marks`, what it
  made of each message, by the message's `id` in the platform's log: `question` (the one it asked),
  `notes` (what it took from it: `{"kind", "label", "value", "quote"}`), `text` (the words of a button
  tapped), and `result` (the outcome a result message gave, shown in its colour).
- `checkin_now(ref)`: staff pressed "Check in now": bring this case's waiting check-in forward, for
  its next scheduled round (`due`) to send. Raises plug.Refused to say why not.
- `medicine_started(ref, until) -> bool`: a doctor added medicine reminders to this case, which end at
  `until` (src/shalamar/medicine.py): it may move a check-in of its own past that; True if it did.
- `study_case(ref)` and `study_rows()`: for a chatbot with a study (src/shalamar/study.py).
- `alerts(patient) -> list[dict]`: after each message it answers: `ref`, `level` ("bad" or
  "warn"), `title` and `detail`, in its own words.

The case list shows only what the platform writes from these: the case number, the initials,
the number's last four digits and who they are to the patient, the age, the colour and the
outcome label, the steps and the reason to look now in the words the chatbot declared once
(Description: outcomes, steps_word, attention_reasons, checked when it is loaded), whether
staff have stopped it and who has the case. No words of a case's own reach the list; they are on
the case page.

A chatbot may give besides: `case_reach(ref)` (household, channel, number), where its cases do not
carry the number; `case_subject(ref)` (who the case is about, for the Audit Log); and `has_case(ref)`
(whether it is still on record), so that a link may name its cases by `ref`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, NamedTuple

from shalamar import chart, plug, programmes, sources, staff_actions

log = logging.getLogger(__name__)
CASE_NUMBER = re.compile(r"^([A-Z]{1,3})-(\d{4,})$")
STATES = ("open", "finished", "stopped")
WHO = ("family", "chatbot", "staff")
# Waiting for its time; sent; answered; to be made by phone; no answer came; not sent after all.
CHECKIN_STATES = ("scheduled", "sent", "answered", "staff_call", "unanswered", "cancelled")


class Case(NamedTuple):
    programme: str
    ref: str
    number: str
    # Its chatbot names its own cases in the Audit Log (`audit_names`): there, and in its assignment, the
    # case goes by its `ref`.
    logged: bool = False


class Reach(NamedTuple):
    """Where a case's family is: their household, and the channel and number to write to."""

    household: str
    channel: str | None
    sender: str | None


def number_of(store: Any, programme: str, ref: str) -> str:
    """The case number, given now if the case has none."""
    return programmes.case_number(programme, store.case_numbers(programme, [ref])[ref])


def numbers(store: Any, programme: str, refs: list[str]) -> dict[str, str]:
    """Case numbers for these cases of a programme, in this order for those not numbered yet."""
    return {ref: programmes.case_number(programme, n) for ref, n in store.case_numbers(programme, refs).items()}


def resolve(store: Any, calls: plug.Calls, case_id: str) -> Case | None:
    """The case a link names: its case number, or a chatbot's own id for it (`has_case`). A case
    its chatbot no longer has (it went with a removed family) is none."""
    m = CASE_NUMBER.match(case_id or "")
    if m:
        programme = next((d.programme for d in programmes.described() if d.case_prefix == m[1]), None)
        if programme is None:
            return None
        row = store.db.execute(
            "SELECT ref FROM case_number WHERE programme=? AND number=?", (programme, int(m[2]))
        ).fetchone()
        if row is None or _gone(calls, programme, row[0]):
            return None
        return Case(programme, row[0], case_id, calls.has(programme, "audit_names"))
    for programme in programmes.known():
        if case_id and calls.has(programme, "has_case") and _asks(calls, programme, "has_case", case_id):
            return Case(programme, case_id, number_of(store, programme, case_id), calls.has(programme, "audit_names"))
    return None


def case_of(store: Any, calls: plug.Calls, number: str, programme: str | None = None) -> tuple[str, str | None]:
    """A chatbot (`programme`, else the one this number is talking to; "" for none) and the case the
    family is on with it now, as it says (`case_of`), for the messages staff send it. The case is
    None if it says none or fails."""
    bot = programme or (store.route(number) or {}).get("bot") or ""
    if not bot or not calls.has(bot, "case_of"):
        return bot, None
    try:
        return bot, calls(bot, "case_of", number)
    except plug.Calls.Failed:
        return bot, None


def _asks(calls: plug.Calls, programme: str, hook: str, *args: Any) -> bool:
    try:
        return bool(calls(programme, hook, *args))
    except plug.Calls.Failed:
        return False


def _gone(calls: plug.Calls, programme: str, ref: str) -> bool:
    return calls.has(programme, "has_case") and not _asks(calls, programme, "has_case", ref)


def initials(name: str | None) -> str:
    return programmes.initials(name)


# What a chatbot may give for a case in its list, and of what kind.
_TIMES = ("started_at", "last_at", "completed_at")
_KEYS = {"ref", "patient", "phone", "household", "state", "outcome", "subject_ref", "age_months", "steps",
         "attention", "not_covered", "differs_today", *_TIMES}  # fmt: skip
_REF = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PHONE = re.compile(r"^\+?\d{6,15}$")
AGE_MAX = 240  # months
# A chatbot's case state, in the list's words.
_STATE = {"open": "active", "finished": "complete", "stopped": "abandoned"}


def _time(value: Any) -> bool:
    try:
        datetime.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def _whole(value: Any, most: int | None = None) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0 and (most is None or value <= most)


def row_problem(row: Any, described: plug.Description) -> str | None:
    """Why a chatbot's case cannot go on the list, or None: only the keys above, each of its kind,
    so no words of the case's own can reach the list."""
    if not isinstance(row, dict):
        return "not a dict"
    if extra := set(row) - _KEYS:
        return f"unknown keys: {', '.join(sorted(extra))}"
    if not _REF.match(str(row.get("ref") or "")):
        return "ref must be an id"
    if row.get("state") not in STATES or not _declared(described, row.get("outcome")):
        return "state is not one of the agreed, or outcome not one of its declared outcomes"
    if not _declared(described, row.get("differs_today")) or not isinstance(row.get("not_covered", False), bool):
        return "differs_today or not_covered is not of its kind"
    if not isinstance(row.get("patient"), str):
        return "patient must be the name"
    if not _time(row.get("started_at")) or any(row.get(k) is not None and not _time(row[k]) for k in _TIMES):
        return "a time is not an ISO time"
    if row.get("phone") is not None and not _PHONE.match(str(row["phone"])):
        return "phone must be a number"
    for key in ("household", "subject_ref"):
        if row.get(key) is not None and not _REF.match(str(row[key])):
            return f"{key} must be an id"
    if row.get("age_months") is not None and not _whole(row["age_months"], AGE_MAX):
        return f"age_months must be a whole number of months, 0 to {AGE_MAX}"
    if row.get("steps") is not None and not (_whole(row["steps"]) and described.steps_word[0]):
        return "steps must be a whole number, with a declared steps_word"
    if row.get("attention") is not None and row["attention"] not in dict(described.attention_reasons):
        return "attention must be one of its declared attention_reasons"
    return None


def _declared(described: plug.Description, outcome: Any) -> bool:
    """None, or the id of one of the chatbot's outcomes."""
    return outcome is None or any(o.id == outcome for o in described.outcomes)


def _checked_case(row: Any) -> dict | None:
    """A chatbot's case for its own page (`case`), if it is in the shape; None if not. The page
    shows the chatbot's own words; the list never does."""
    if not isinstance(row, dict) or not str(row.get("ref") or "").strip():
        return None
    if row.get("state") not in STATES:
        return None
    if row.get("steps") is not None and not _whole(row["steps"]):
        raise ValueError("steps is how many, as in the list: the route is `answered`")
    return row


def age_text(months: int | None) -> str | None:
    """Beside the patient in the list: "7 mo" under two years, "3 yr" from then."""
    if months is None:
        return None
    return f"{months} mo" if months < 24 else f"{months // 12} yr"


CASES_WAIT = 5.0  # seconds the chatbots have, all at once, to list their cases: the page asks every 3


def case_rows(store: Any, calls: plug.Calls, user: dict) -> list[dict]:
    """Every case this staff member may see, in the list's shape, programme by programme in their
    order. A chatbot that fails or is slow is left out of this load, and the page says so
    (`without_cases`); the others still show."""
    seen = programmes.of_staff(user)
    asked = [p for p in programmes.known() if p in seen and calls.has(p, "cases")]
    got = calls.each(asked, "cases", CASES_WAIT)
    for programme in asked:
        (calls.no_cases.discard if programme in got else calls.no_cases.add)(programme)
    return [row for programme in asked if programme in got for row in _rows(store, calls, programme, got[programme])]


def without_cases(calls: plug.Calls, user: dict) -> list[str]:
    """The names of this staff member's chatbots whose cases the list could not show when it was last
    read, or that did not start on the staff pages: never taken for "no cases"."""
    seen = programmes.of_staff(user)
    return [
        d.name
        for d in programmes.described()
        if d.programme in seen and (d.programme in calls.no_cases or d.programme not in calls.bots)
    ]


def _rows(store: Any, calls: plug.Calls, programme: str, got: Any) -> list[dict]:
    """A chatbot's cases (`got`, from its `cases`), in the list's shape."""
    described = next(d for d in programmes.described() if d.programme == programme)
    rows, withheld = [], []
    for row in got or []:
        if (problem := row_problem(row, described)) is None:
            rows.append(row)
            continue
        log.warning("a case not in the list's shape", extra={"bot": programme, "detail": problem})
        if isinstance(row, dict) and _REF.match(str(row.get("ref") or "")):
            withheld.append(_kept_of(described, row))
    if withheld or len(rows) < len(got or []):
        _wrong_shape(store, described)
    every = rows + withheld
    order = sorted(every, key=lambda r: (r.get("started_at") or "", str(r["ref"])))
    numbers = store.case_numbers(programme, [str(r["ref"]) for r in order])
    logged = calls.has(programme, "audit_names")
    number = {str(r["ref"]): programmes.case_number(programme, numbers[str(r["ref"])]) for r in every}
    return [_row(store, described, r, number[str(r["ref"])], logged) for r in rows] + [
        {**_row(store, described, r, number[str(r["ref"])], logged), "attention": WITHHELD} for r in withheld
    ]


WITHHELD = "Details withheld: chatbot sent them in the wrong shape"


def _kept_of(described: plug.Description, row: dict) -> dict:
    """What the platform keeps of a case its chatbot sent in the wrong shape: its id, and only those
    of its values that are each of their kind (the outcome, the family's number, the times). Never
    the name or anything else of the chatbot's."""
    kept: dict = {"ref": str(row["ref"]), "patient": "", "state": "open", "outcome": None, "started_at": ""}
    if row.get("state") in STATES:
        kept["state"] = row["state"]
    if _declared(described, row.get("outcome")):
        kept["outcome"] = row.get("outcome")
    if row.get("phone") is not None and _PHONE.match(str(row["phone"])):
        kept["phone"] = str(row["phone"])
    if row.get("household") is not None and _REF.match(str(row["household"])):
        kept["household"] = str(row["household"])
    for key in _TIMES:
        if row.get(key) is not None and _time(row[key]):
            kept[key] = str(row[key])
    return kept


def _wrong_shape(store: Any, described: plug.Description) -> None:
    """That chatbot's staff told, once a day, that some of its cases are listed without details."""
    store.add_alert(
        "cases_wrong_shape",
        f"The {described.name} chatbot sent cases in the wrong shape: their details are withheld",
        level="warn",
        key=f"cases_wrong_shape:{described.programme}:{datetime.now(UTC):%Y-%m-%d}",
        programme=described.programme,
    )


def _row(store: Any, described: plug.Description, r: dict, number: str, logged: bool) -> dict:
    """One case in the list: the chatbot's few words, the rest the platform's own."""
    ref = str(r["ref"])
    # Where the family is: the number the case's first message came from, else the one the chatbot
    # gives, else the one their household was made for.
    first = store.first_contact(ref, described.programme)
    home = str(r.get("household") or "")
    if first:
        channel, phone = first
    elif r.get("phone"):
        channel, phone = "whatsapp", str(r["phone"])
    else:
        channel, phone = store.household_contact(home) or ("", "")
    home = home or (store.family_of(channel, phone) if phone else "")
    held = store.held(home, described.programme) if home else None
    doctor = store.doctor_active(channel, phone) if phone and (first or r.get("phone")) else None
    return {
        "id": number,
        "programme": described.programme,
        "case_number": number,
        "family": home,
        "who": staff_actions.who(channel, phone),
        "relation": store.relation_of(phone) if phone else "",
        "patient": initials(r.get("patient")),
        "subject": str(r.get("subject_ref") or ""),
        "subject_note": age_text(r.get("age_months")),
        "progress": _steps(described, r.get("steps")),
        "attention": dict(described.attention_reasons).get(r["attention"]) if r.get("attention") else None,
        "state": _STATE[r["state"]],
        "outcome": sources.outcome(described, r.get("outcome")),
        "differs_today": sources.outcome(described, r.get("differs_today")),
        "not_covered": bool(r.get("not_covered")),
        "started_at": str(r.get("started_at") or ""),
        "last_at": store.last_message_at(ref, described.programme)
        or r.get("last_at")
        or r.get("completed_at")
        or str(r.get("started_at") or ""),
        "completed_at": r.get("completed_at") or None,
        "stopped_at": held["at"] if held else None,
        "withdrawn_at": store.withdrawn_at(phone, described.programme) if phone else None,
        "since_stop": store.written_since_hold(home, ref, described.programme) if held else 0,
        "assignment": _assignee(store, ref if logged else number),
        "doctor": {"by": doctor["by"], "until": doctor["until"]} if doctor else None,
    }


def _steps(described: plug.Description, n: int | None) -> str | None:
    one, many = described.steps_word
    return f"{n} {one if n == 1 else many}" if n is not None and one else None


def _assignee(store: Any, number: str) -> dict | None:
    a = store.assignment(number)
    if not a or not a.get("assignee_id"):
        return None
    return {"assignee_id": a["assignee_id"], "assignee_name": a["assignee_name"], "status": a["status"]}


def case_page(store: Any, calls: plug.Calls, case: Case) -> dict | None:
    """One case's page, made from what its chatbot gives of it (`case`); None if it does not have it.
    Raises plug.Calls.Failed if the chatbot fails, or gives a case that is not in the shape."""
    if not calls.has(case.programme, "case"):
        return None
    row = calls(case.programme, "case", case.ref)
    try:
        return _shared_page(store, calls, case, row)
    except Exception as exc:  # whatever is wrong with it: this case alone does not open, and why is logged
        log.exception("a case not in the shape", extra={"bot": case.programme, "case": case.number})
        raise plug.Calls.Failed(f"{case.programme}: a case not in the shape") from exc


def _shared_page(store: Any, calls: plug.Calls, case: Case, given: Any) -> dict | None:
    row = _checked_case(given)
    described = next(d for d in programmes.described() if d.programme == case.programme)
    if row is None or not _declared(described, row.get("outcome")):
        return None
    sections = [
        {"heading": str(s.get("heading") or ""), "lines": [str(x) for x in (s.get("lines") or [])]}
        for s in (row.get("sections") or [])
        if isinstance(s, dict)
    ]
    marks = row.get("marks") or {}
    chat = _kept_conversation(store, case, described, marks) or [
        _as_message(m) for m in (row.get("conversation") or []) if _said(m)
    ]
    route = chart.route(described, row) if described.path else None
    checkins = _checkins(described, row)
    asked = {m["question"] for m in chat if m["question"]} | {s["sign"] for s in (route or {}).get("steps", [])}
    where = reach_of(store, calls, case, row)
    stopped = bool(store.held(where.household, case.programme)) if where else False
    return {
        "id": case.number,
        "programme": case.programme,
        "programme_name": described.name,
        "case_number": case.number,
        "state": row["state"],
        "outcome": sources.outcome(described, row.get("outcome")),
        "told": str(row.get("told") or ""),
        "patient": {
            "name": str(row.get("patient") or ""),
            "mr": str(row["mr"]) if row.get("mr") else None,
            "who": staff_actions.who("phone", (where.sender or "") if where else ""),
        },
        "about": [str(x) for x in (row.get("about") or [])],
        "started_at": str(row.get("started_at") or ""),
        "last_at": str(row.get("last_at") or ""),
        "sections": sections,
        "rules_version": str(row.get("rules_version") or ""),
        "reasons": [_reason(described, r) for r in (row.get("reasons") or []) if isinstance(r, dict)],
        "cautious": [_reason(described, r) for r in (row.get("cautious") or []) if isinstance(r, dict)],
        "conversation": chat,
        "route": route,
        "questions": {k: sources.about(described, q) for k, q in dict(described.questions).items() if k in asked},
        "checkins": checkins,
        "can_check_in": calls.has(case.programme, "checkin_now")
        and not stopped
        and any(c["status"] == "scheduled" for c in checkins),
        "staff_messages": [dict(m) for m in described.staff_messages],
        "can_stop": bool(described.stopped_line),
        "reminders": described.reminders is not None,
        "study": described.study is not None,
        "stopped": stopped,
    }


def _checkins(described: plug.Description, row: dict) -> list[dict]:
    """A case's check-ins as its chatbot gives them (`checkins`), oldest first; one that is not in the
    shape is left out and logged."""
    out = []
    for c in row.get("checkins") or []:
        if not isinstance(c, dict) or c.get("status") not in CHECKIN_STATES or not _time(c.get("due_at")):
            log.warning("a check-in not in the shape", extra={"bot": described.programme})
            continue
        out.append(
            {
                "status": c["status"],
                "due_at": str(c["due_at"]),
                **{k: str(c[k]) if _time(c.get(k)) else None for k in ("sent_at", "answered_at")},
                "outcome": checkin_result(described, c.get("outcome")),
                "note": str(c.get("note") or ""),
                "answers": [
                    {"question": str(a.get("question") or ""), "answer": str(a.get("answer") or "")}
                    for a in (c.get("answers") or [])
                    if isinstance(a, dict)
                ],
            }
        )
    return out


def checkin_result(described: plug.Description, outcome: str | None) -> dict[str, str] | None:
    """What a check-in came to: one of the chatbot's `checkin_results`, or of its `outcomes` where it
    declares none."""
    return sources.outcome_in(described.checkin_results or described.outcomes, outcome)


def _reason(described: plug.Description, r: dict) -> dict:
    """One of a chatbot's reasons for an outcome, with its source's name and a link to its page."""
    source = str(r.get("source") or "")
    page = r["page"] if isinstance(r.get("page"), int) else None
    return {
        "title": str(r.get("title") or ""),
        "text": str(r.get("text") or ""),
        "colour": (sources.outcome(described, r.get("outcome")) or {}).get("colour"),
        "source": str(r.get("where") or "") or sources.name(described, source),
        "page": page,
        "link": sources.link(described, source, page),
    }


def _said(m: Any) -> bool:
    return isinstance(m, dict) and m.get("who") in WHO


def _as_message(m: dict) -> dict:
    """A message as a chatbot gives it (`case`), when the platform's log has none for the case."""
    who = m["who"]
    return {
        "direction": "in" if who == "family" else "out",
        "kind": "staff" if who == "staff" else "text",
        "text": str(m.get("text") or ""),
        "at": str(m.get("at") or ""),
        "question": None,
    }


def _kept_conversation(store: Any, case: Case, described: plug.Description, marks: Mapping[str, Any]) -> list[dict]:
    """A case's conversation from the platform's log, as the family had it: what the chatbot and the
    family said, with its pictures and buttons, what the family wrote while staff had them, and what
    staff sent. A tap shows the words on the button. A voice note, which reads out the message it goes
    with, is not shown. With each, what its chatbot made of it (`marks`); after one that never reached
    the family, a line that says so (kind "not_sent")."""
    out: list[dict] = []
    offered: dict[str, str] = {}  # the last buttons sent, by id
    for m in store.messages(case.ref, case.programme):
        data = m["data"] or {}
        mark = marks.get(str(m["id"])) or {}
        text = str(mark.get("text") or m["text"] or "")
        if m["direction"] == "in":
            text = offered.get(text, text)
        elif options := data.get("options"):
            offered = {str(o.get("id")): str(o.get("label") or "") for o in options}
        if data.get("place"):
            text = text or f"(map pin: {data['place']})"
        shown = {k: data[k] for k in ("options", "image", "by", "why") if data.get(k)}
        kind = m["kind"] if m["kind"] in _KINDS else "text"
        if result := sources.outcome(described, mark.get("result")):
            kind = "result"
            shown |= {"colour": result["colour"], **{k: str(data[k]) for k in ("header", "action") if data.get(k)}}
        if not text and not data.get("image") and kind != "result":
            continue
        out.append(
            {
                "direction": "in" if m["direction"] == "in" else "out",
                "kind": kind,
                "text": text,
                "at": m["at"],
                "question": mark.get("question") or data.get("question"),
                "notes": [
                    {k: str(n.get(k) or "") for k in ("kind", "label", "value", "quote")}
                    for n in (mark.get("notes") or [])
                    if isinstance(n, dict)
                ],
                "data": shown or None,
            }
        )
    return out


# The kinds of message the page shows in a way of their own; any other is plain words.
_KINDS = ("staff", "doctor", "note", "section", "not_sent")


def reach(store: Any, calls: plug.Calls, case: Case) -> Reach | None:
    """Where the family of a case is, for the shared actions (stop, message, doctor chat): as its
    chatbot says (`case_reach`), or from its plain `case`. Raises plug.Calls.Failed if it fails."""
    if calls.has(case.programme, "case_reach"):
        where = calls(case.programme, "case_reach", case.ref)
        return Reach(*where) if where else None
    if not calls.has(case.programme, "case"):
        return None
    return reach_of(store, calls, case, _checked_case(calls(case.programme, "case", case.ref)) or {})


def reach_of(store: Any, calls: plug.Calls, case: Case, row: Mapping[str, Any]) -> Reach | None:
    """Where the family of a case is, given what its chatbot gave of it (`case`)."""
    if calls.has(case.programme, "case_reach"):
        where = calls(case.programme, "case_reach", case.ref)
        return Reach(*where) if where else None
    phone = str(row.get("phone") or "")
    home = store.family_of("whatsapp", phone) if phone else ""
    return Reach(home, "whatsapp", phone) if home else None


def patient(calls: plug.Calls, programme: str, ref: str) -> str:
    """Who a case is about, by name, as its page shows them; "" if its chatbot does not say or fails."""
    try:
        row = _checked_case(calls(programme, "case", ref)) if calls.has(programme, "case") else None
        return str((row or {}).get("patient") or "")
    except plug.Calls.Failed:
        return ""


def subject(calls: plug.Calls, case: Case) -> str:
    """Who the case is about, as its chatbot names them (`case_subject`: a child's id), for the
    Audit Log; "" if it does not say or fails."""
    if not calls.has(case.programme, "case_subject"):
        return ""
    try:
        return str(calls(case.programme, "case_subject", case.ref) or "")
    except plug.Calls.Failed:
        return ""
