"""Registering people for any chatbot on the shared number, and giving their codes (the Patient
Registry; agreed with Nifra, 23 Dec 2026).

A chatbot declares who staff register for it (`Description.registers`: src/shalamar/plug.py). The
platform draws the form from that, checks what is entered, and gives each person their own code
(src/shalamar/codes.py). It keeps the people itself (store/people.py), unless the chatbot keeps its
own, through these optional hooks, called on its own threads (plug.Calls); `by` is the staff
member's `{"username", "name"}`:

- `register_subject(phone, values, by, confirmed)`: check and keep a person; `{"id"}`, with any
  `warnings` for staff, or `{"error"}`. An error with `needs_confirm` (a possible duplicate) is
  shown with `duplicate`, and staff may go ahead (`confirmed`).
- `subjects(phone)`: who is on this number: `[{"id", "values"}]`.
- `edit_subject(id, values, by, confirmed)`: correct a person; `{"ok": True}` or `{"error"}`.
- `subject_label(id)`: what to call a person in a message to the family.

The first three go together: a chatbot has all of them or none (plug.bot_problem).

Staff register only for the programmes their account works in. Of any other on the number they are
told that there is one, never which or who.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from shalamar import access as acc
from shalamar import clock, codes, plug, programmes, settings
from shalamar.plug import Field, Registers
from shalamar.store import normalise_phone

RELATIONS = ("Mother", "Father", "Guardian")
NOTHING_TO_FILL = Registers(fields=())  # a chatbot that declares no one: one code for the number
VALUE_MAX = 200
STATE_TEXT = {codes.WAITING: "Waiting for code", codes.ACTIVE: "Active", codes.EXPIRED: "Code expired"}

NOT_YOURS = {"error": "Your account does not work in this chatbot.", "refused": True}
NOT_REGISTERED = {"error": "This number is not registered."}
NO_ONE = {"error": "That person is not registered on this number."}
CANNOT_NOW = {"error": "This chatbot's records cannot be reached just now. Nothing was saved. Try again."}


def declared(programme: str) -> Registers:
    d = next(d for d in programmes.described() if d.programme == programme)
    return d.registers or NOTHING_TO_FILL


def forms(user: dict) -> list[dict]:
    """What to fill in for each programme this staff member registers for."""
    mine = programmes.of_staff(user)
    return [_form(p) for p in programmes.known() if p in mine]


def _form(programme: str) -> dict:
    r = declared(programme)
    return {
        "programme": programme,
        "name": programmes.name(programme),
        "one": r.one,
        "many": r.many,
        "several": r.several,
        "fields": [
            {"id": f.id, "label": f.label, "kind": f.kind, "required": f.required, "options": list(f.options)}
            for f in r.fields
        ],
    }


# ---- checking what staff enter ---------------------------------------------------------------


def clean(fields: tuple[Field, ...], values: dict[str, str]) -> tuple[dict[str, str], str | None]:
    """What was entered, tidied, for these fields only; and what is wrong with it."""
    if unknown := set(values) - {f.id for f in fields}:
        return {}, f"Not one of this chatbot's details: {', '.join(sorted(unknown))}."
    out, wrong = {}, []
    for f in fields:
        value = " ".join(str(values.get(f.id) or "").split())
        if not value:
            if f.required:
                wrong.append(f"{f.label}: fill this in.")
            continue
        if problem := _problem(f, value):
            wrong.append(f"{f.label}: {problem}")
        out[f.id] = value
    return out, " ".join(wrong) or None


def _problem(f: Field, value: str) -> str | None:
    if len(value) > VALUE_MAX:
        return f"at most {VALUE_MAX} characters."
    if f.kind == "choice" and value not in f.options:
        return "choose one from the list."
    if f.kind == "date":
        try:
            given = date.fromisoformat(value)
        except ValueError:
            return "enter a date."
        if given > clock.today():
            return "this date is in the future."
    return None


def _shared_mr(store: Any, programme: str, values: dict[str, str], but: str | None = None) -> str | None:
    """An MR number another of this programme's people has."""
    for f in declared(programme).fields:
        value = values.get(f.id) if f.kind == "mr" else None
        if value and any(p["id"] != but for p in store.people_with(programme, f.id, value)):
            return f"{f.label} {value} is already registered for this chatbot."
    return None


# ---- who is on a number ----------------------------------------------------------------------


def people(store: Any, calls: plug.Calls, programme: str, phone: str) -> list[dict]:
    """This programme's people on this number, by the chatbot's records or the platform's. Raises
    plug.Calls.Failed when the chatbot cannot say."""
    if calls.has(programme, "subjects"):
        found = calls(programme, "subjects", phone) or []
    else:
        found = store.people(programme, phone)
    return [{"id": str(p["id"]), "values": {k: str(v or "") for k, v in p["values"].items()}} for p in found]


def number(store: Any, calls: plug.Calls, user: dict, phone: str) -> dict:
    """One number, for the Patient Registry: its people and codes in each of this staff member's
    programmes. Looking is recorded. A number not registered yet is an empty one, to register."""
    phone = normalise_phone(phone)
    if len(phone) < 10:
        return {"error": "Enter the mobile number in full, for example 0300 1234567."}
    e = store.enrolment(phone)
    has = store.programmes(phone)
    mine = programmes.of_staff(user)
    on = {p: _people_or_none(store, calls, p, phone) for p in programmes.known() if p in mine}
    if e is not None:
        store.audit("family_opened", sender_id=phone, detail=f"by {user['username']}")
    return {
        "phone": phone,
        "registered": e is not None,
        "state": acc.state_of(e),
        "relation": store.relation_of(phone),
        "language": store.family_language(phone),
        "elsewhere": bool(has - mine),
        "programmes": [
            {
                **_form(p),
                "on": p in has,
                "consent": store.consent(phone, p),
                "failed": found is None,
                "people": [_row(store, p, one) for one in found or []],
                "same_person": _same_person(p, on),
            }
            for p, found in on.items()
        ],
    }


def _people_or_none(store: Any, calls: plug.Calls, programme: str, phone: str) -> list[dict] | None:
    try:
        return people(store, calls, programme, phone)
    except plug.Calls.Failed:
        return None


def _row(store: Any, programme: str, person: dict) -> dict:
    state = codes.state(store, programme, person["id"])
    return {**person, "code_state": state, "code_state_text": STATE_TEXT[state]}


def _same_person(programme: str, on: dict[str, list[dict] | None]) -> list[dict]:
    """People already on the number in this staff member's other programmes, with those of their
    details this programme asks for too: staff copy them instead of typing them again."""
    out = []
    for other, found in on.items():
        if other == programme:
            continue
        pairs = _alike(declared(other).fields, declared(programme).fields)
        for person in found or []:
            values = {to.id: v for has, to in pairs if (v := person["values"].get(has.id)) and not _problem(to, v)}
            if "name" in values:
                out.append({"from": programmes.name(other), "values": values})
    return out


def _alike(theirs: tuple[Field, ...], ours: tuple[Field, ...]) -> list[tuple[Field, Field]]:
    """The details two programmes both ask for: of one id and kind, or the MR number, whatever each
    calls it."""
    out = []
    for f in ours:
        same = [t for t in theirs if t.kind == f.kind and (t.id == f.id or f.kind == "mr")]
        if len(same) == 1:
            out.append((same[0], f))
    return out


# ---- registering, correcting, a new code -----------------------------------------------------


def register(
    store: Any,
    calls: plug.Calls,
    user: dict,
    programme: str,
    phone: str,
    values: dict[str, str],
    *,
    relation: str = "",
    agreed: bool = False,
    confirmed: bool = False,
) -> dict:
    """One person for one programme, on a new number or one already registered (which stays open for
    its other programmes: programmes.add_programmes), and their code, to show once."""
    if programme not in programmes.of_staff(user):
        return NOT_YOURS
    r = declared(programme)
    if not agreed:
        return {"error": f"Tick that the family has agreed to {programmes.name(programme)} before registering."}
    phone = normalise_phone(phone)
    if len(phone) < 10:
        return {"error": "Enter the mobile number in full, for example 0300 1234567."}
    if relation and relation not in RELATIONS:
        return {"error": f"Who the number belongs to is one of {', '.join(RELATIONS)}."}
    tidy, wrong = clean(r.fields, values)
    if wrong:
        return {"error": wrong}
    try:
        if not r.several and people(store, calls, programme, phone):
            return {
                "error": f"This number already has a {r.one} for {programmes.name(programme)}: correct their details."
            }
        kept = _keep(store, calls, user, programme, phone, tidy, confirmed)
    except plug.Calls.Failed:
        return CANNOT_NOW
    if "error" in kept:
        return kept
    new = store.enrolment(phone) is None
    programmes.add_programmes(store, phone, {programme}, by=user["name"])
    if new or relation:
        store.link_phone(phone, store.household_for("phone", phone), relation)
    store.audit(
        "person_registered",
        sender_id=phone,
        subject=kept["id"],
        detail=f"{programmes.name(programme)}, agreed at registration by {user['username']}",
    )
    return {**_issue(store, programme, kept["id"], phone, user), "warnings": list(kept.get("warnings") or [])}


def _by(user: dict) -> dict:
    return {"username": user["username"], "name": user["name"]}


def _keep(
    store: Any, calls: plug.Calls, user: dict, programme: str, phone: str, values: dict[str, str], confirmed: bool
) -> dict:
    if calls.has(programme, "register_subject"):
        return dict(calls(programme, "register_subject", phone, values, _by(user), confirmed))
    if taken := _shared_mr(store, programme, values):
        return {"error": taken}
    return {"id": store.add_person(programme, phone, values, by=user["name"])}


def _issue(store: Any, programme: str, person: str, phone: str, user: dict) -> dict:
    code = codes.issue(store, programme, person, phone, by=user["name"])
    return {
        "ok": True,
        "programme": programme,
        "id": person,
        "phone": phone,
        "code": code,
        "qr_url": qr_url(code),
        "code_hours": acc.OTP_VALID_HOURS,
        "warnings": [],
    }


def qr_url(code: str) -> str:
    """What a code's QR code opens: WhatsApp, in a chat with the shared number, the code already
    typed in (wa.me); the family presses send. Blank when WHATSAPP_NUMBER is not set."""
    digits = "".join(c for c in settings.get().whatsapp_number if c.isdigit())
    return f"https://wa.me/{digits}?text={code}" if digits else ""


def _found(store: Any, calls: plug.Calls, user: dict, programme: str, phone: str, person: str) -> dict | None:
    """What stops this staff member changing this person on this number, or None."""
    if programme not in programmes.of_staff(user):
        return NOT_YOURS
    if programme not in store.programmes(phone):
        return NOT_REGISTERED
    if not any(p["id"] == person for p in people(store, calls, programme, phone)):
        return NO_ONE
    return None


def edit(
    store: Any,
    calls: plug.Calls,
    user: dict,
    programme: str,
    phone: str,
    person: str,
    values: dict[str, str],
    *,
    confirmed: bool = False,
) -> dict:
    """Correct a person's details."""
    phone = normalise_phone(phone)
    try:
        if stop := _found(store, calls, user, programme, phone, person):
            return stop
        tidy, wrong = clean(declared(programme).fields, values)
        if wrong:
            return {"error": wrong}
        if calls.has(programme, "edit_subject"):
            out = dict(calls(programme, "edit_subject", person, tidy, _by(user), confirmed))
            if "error" in out:
                return out
        else:
            if taken := _shared_mr(store, programme, tidy, but=person):
                return {"error": taken}
            store.edit_person(programme, person, tidy)
    except plug.Calls.Failed:
        return CANNOT_NOW
    store.audit(
        "person_edited",
        sender_id=phone,
        subject=person,
        detail=f"{programmes.name(programme)} by {user['username']}",
    )
    return {"ok": True}


def new_code(store: Any, calls: plug.Calls, user: dict, programme: str, phone: str, person: str) -> dict:
    """A fresh code for a person: lost, not used in time, or a new phone. The earlier one stops."""
    phone = normalise_phone(phone)
    try:
        if stop := _found(store, calls, user, programme, phone, person):
            return stop
    except plug.Calls.Failed:
        return CANNOT_NOW
    store.audit(
        "person_code_issued",
        sender_id=phone,
        subject=person,
        detail=f"{programmes.name(programme)} by {user['username']}",
    )
    return _issue(store, programme, person, phone, user)
