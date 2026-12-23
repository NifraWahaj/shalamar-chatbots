"""Every programme's cases on the staff pages, in one shape (step 5).

A case is named by its case number ("P-0001"): the programme's prefix and its number, given once
and never reused (store.case_numbers). Links to a case use it; a link with a chatbot's own id for
the case (a paediatric check's id, as its alerts give) still opens it.

Every chatbot shows its cases through optional hooks (router.Bot), called on its own threads within
its own time limit (plug.Calls). The plain ones:

- `cases() -> list[dict]`: each case: `ref` (its own id), `patient` (the name), `phone` (the
  family's number), `started_at`, `last_at`, `state` ("open", "finished" or "stopped") and
  `urgency` ("red", "yellow", "green" or None).
- `case(ref) -> dict`: one case: the same, plus `sections` (each `{"heading", "lines"}`: what it
  decided and why, in its own words) and `conversation` (each `{"who": "family" | "chatbot" |
  "staff", "text", "at"}`).
- `alerts(patient) -> list[dict]`: after each message it answers: `ref`, `level` ("bad" or
  "warn"), `title` and `detail`, in its own words.

The case list shows only what the platform makes from these: the case number, the initials, the
number's last four digits, the colour and the outcome label the chatbot declared
(Description.outcome_labels). No words of a chatbot's reach the list; they are on the case page.

A chatbot with its own case page in the staff API's contract gives instead (the paediatric chatbot):
`case_rows()` (its cases already in the list's shape, numbered with `numbers`), `case_page(ref)` (its
page, in its `case_model`), `case_reach(ref)` (household, channel, number), `case_subject(ref)` (who
the case is about, for the Audit Log) and `has_case(ref)` (whether it is still on record).
"""

from __future__ import annotations

import contextlib
import re
from typing import Any, NamedTuple

from shalamar import plug, programmes, staff_actions

CASE_NUMBER = re.compile(r"^([A-Z]{1,3})-(\d{4,})$")
STATES = ("open", "finished", "stopped")
COLOURS = plug.OUTCOME_COLOURS
WHO = ("family", "chatbot", "staff")


class Case(NamedTuple):
    programme: str
    ref: str
    number: str
    # Its chatbot shows its own case page, made from the platform's message log by `ref` (the
    # paediatric chatbot's): staff messages to the family are kept under the case there.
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
        return Case(programme, row[0], case_id, calls.has(programme, "case_page"))
    for programme in programmes.known():
        if case_id and calls.has(programme, "has_case") and _asks(calls, programme, "has_case", case_id):
            return Case(programme, case_id, number_of(store, programme, case_id), calls.has(programme, "case_page"))
    return None


def case_of(store: Any, calls: plug.Calls, number: str) -> str | None:
    """The case a number's family is on now, as the chatbot it is talking to says (`case_of`), for
    the messages staff send it; None if it says none or fails."""
    route = store.route(number) or {}
    bot = route.get("bot") or ""
    if not bot or not calls.has(bot, "case_of"):
        return None
    try:
        return calls(bot, "case_of", number)
    except plug.Calls.Failed:
        return None


def _asks(calls: plug.Calls, programme: str, hook: str, *args: Any) -> bool:
    try:
        return bool(calls(programme, hook, *args))
    except plug.Calls.Failed:
        return False


def _gone(calls: plug.Calls, programme: str, ref: str) -> bool:
    return calls.has(programme, "has_case") and not _asks(calls, programme, "has_case", ref)


def initials(name: str | None) -> str:
    return programmes.initials(name)


def _checked_row(row: Any) -> dict | None:
    """A chatbot's case, if it is in the shape; None (and left out) if not."""
    if not isinstance(row, dict) or not str(row.get("ref") or "").strip():
        return None
    if row.get("state") not in STATES or row.get("urgency") not in (*COLOURS, None):
        return None
    return row


def case_rows(store: Any, calls: plug.Calls, user: dict) -> list[dict]:
    """Every case this staff member may see, in the list's shape, programme by programme in their
    order. A chatbot that fails or is slow is left out of this load; the others still show."""
    out: list[dict] = []
    seen = programmes.of_staff(user)
    for programme in programmes.known():
        if programme not in seen:
            continue
        if calls.has(programme, "case_rows"):
            with contextlib.suppress(plug.Calls.Failed):
                out += list(calls(programme, "case_rows") or [])
            continue
        out += _plain_rows(store, calls, programme)
    return out


def _plain_rows(store: Any, calls: plug.Calls, programme: str) -> list[dict]:
    """A chatbot's plain cases (`cases`), in the list's shape."""
    out: list[dict] = []
    if calls.has(programme, "cases"):
        try:
            got = calls(programme, "cases")
        except plug.Calls.Failed:
            return out
        rows = [r for r in (_checked_row(x) for x in (got or [])) if r]
        numbers = store.case_numbers(
            programme, [str(r["ref"]) for r in sorted(rows, key=lambda r: r.get("started_at") or "")]
        )
        described = next(d for d in programmes.described() if d.programme == programme)
        for r in rows:
            ref = str(r["ref"])
            phone = str(r.get("phone") or "")
            home = store.family_of("whatsapp", phone) if phone else ""
            held = store.held(home) if home else None
            number = programmes.case_number(programme, numbers[ref])
            colour = r.get("urgency")
            out.append(
                {
                    "id": number,
                    "programme": programme,
                    "case_number": number,
                    "family": home,
                    "who": staff_actions.who("phone", phone),
                    "relation": "",
                    "child": initials(r.get("patient")),
                    "child_id": "",
                    "child_months": None,
                    "on_record": True,
                    "mr": None,
                    "state": r["state"],
                    "colour": {"red": "pink"}.get(str(colour), colour) if colour else None,
                    "outcome_label": dict(described.outcome_labels).get(str(colour)) if colour else None,
                    "not_covered": False,
                    "escalated": False,
                    "whatsapp": True,
                    "started_at": str(r.get("started_at") or ""),
                    "last_at": str(r.get("last_at") or r.get("started_at") or ""),
                    "completed_at": None,
                    "stopped_at": held["at"] if held else None,
                    "since_stop": 0,
                    "cannot_go_at": None,
                    "answers": 0,
                    "assignment": _assignee(store, number),
                    "checkin": None,
                    "doctor": store.doctor_active("whatsapp", phone) if phone else None,
                }
            )
    return out


def _assignee(store: Any, number: str) -> dict | None:
    a = store.assignment(number)
    if not a or not a.get("assignee_id"):
        return None
    return {"assignee_id": a["assignee_id"], "assignee_name": a["assignee_name"], "status": a["status"]}


def case_page(store: Any, calls: plug.Calls, case: Case) -> dict | None:
    """One case's page: its chatbot's own (`case_page`), or the shared shape made from its plain
    `case`; None if it does not have it. Raises plug.Calls.Failed if the chatbot fails."""
    if calls.has(case.programme, "case_page"):
        return dict(calls(case.programme, "case_page", case.ref))
    if not calls.has(case.programme, "case"):
        return None
    row = _checked_row(calls(case.programme, "case", case.ref))
    if row is None:
        return None
    described = next(d for d in programmes.described() if d.programme == case.programme)
    colour = row.get("urgency")
    sections = [
        {"heading": str(s.get("heading") or ""), "lines": [str(x) for x in (s.get("lines") or [])]}
        for s in (row.get("sections") or [])
        if isinstance(s, dict)
    ]
    chat = [
        {"who": m.get("who"), "text": str(m.get("text") or ""), "at": str(m.get("at") or "")}
        for m in (row.get("conversation") or [])
        if isinstance(m, dict) and m.get("who") in WHO
    ]
    phone = str(row.get("phone") or "")
    return {
        "id": case.number,
        "programme": case.programme,
        "programme_name": described.name,
        "case_number": case.number,
        "state": row["state"],
        "colour": {"red": "pink"}.get(str(colour), colour) if colour else None,
        "outcome_label": dict(described.outcome_labels).get(str(colour)) if colour else None,
        "patient": {"name": str(row.get("patient") or ""), "mr": None, "who": staff_actions.who("phone", phone)},
        "started_at": str(row.get("started_at") or ""),
        "last_at": str(row.get("last_at") or ""),
        "sections": sections,
        "conversation": chat,
        "staff_messages": [dict(m) for m in described.staff_messages],
        "can_stop": bool(described.stopped_line),
        "stopped": bool(store.held(store.family_of("whatsapp", phone))) if phone else False,
    }


def reach(store: Any, calls: plug.Calls, case: Case) -> Reach | None:
    """Where the family of a case is, for the shared actions (stop, message, doctor chat): as its
    chatbot says (`case_reach`), or from its plain `case`. Raises plug.Calls.Failed if it fails."""
    if calls.has(case.programme, "case_reach"):
        where = calls(case.programme, "case_reach", case.ref)
        return Reach(*where) if where else None
    if not calls.has(case.programme, "case"):
        return None
    row = _checked_row(calls(case.programme, "case", case.ref))
    phone = str((row or {}).get("phone") or "")
    home = store.family_of("whatsapp", phone) if phone else ""
    return Reach(home, "whatsapp", phone) if home else None


def subject(calls: plug.Calls, case: Case) -> str:
    """Who the case is about, as its chatbot names them (`case_subject`: a child's id), for the
    Audit Log; "" if it does not say or fails."""
    if not calls.has(case.programme, "case_subject"):
        return ""
    try:
        return str(calls(case.programme, "case_subject", case.ref) or "")
    except plug.Calls.Failed:
        return ""
