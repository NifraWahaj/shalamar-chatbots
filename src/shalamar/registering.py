"""Registering people for any chatbot on the shared number, and giving their codes (the Patient
Registry; agreed 23 Dec 2026).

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
- `find_subjects(words)`: the numbers whose people have these words in a name or an MR number.
- `subject_label(id)`: what to call a person in a message to the family.

The first four go together: a chatbot has all of them or none (plug.bot_problem).

Staff register only for the programmes their account works in. Of any other on the number they are
told that there is one, never which or who.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from shalamar import access as acc
from shalamar import clock, codes, languages, lines, plug, programmes, settings
from shalamar.plug import Field, Registers
from shalamar.store import normalise_phone

RELATIONS = ("Mother", "Father", "Guardian")
NOTHING_TO_FILL = Registers(fields=())  # a chatbot that declares no one: one code for the number
VALUE_MAX = 200
STATE_TEXT = {codes.WAITING: "Waiting for code", codes.ACTIVE: "Active", codes.EXPIRED: "Code expired"}

FOUND_MAX = 50  # as many numbers as a search or the opening list gives
SHORTEST = 3  # characters (or digits) to search by: never the whole registry in one go

NOT_YOURS: dict[str, Any] = {"error": "Your account does not work in this chatbot.", "refused": True}
NOT_REGISTERED = {"error": "This number is not registered."}
ALREADY = {"error": "This number is already registered. Open the family to add a person."}
ELSEWHERE = {"error": "This number already uses another Shalamar chatbot."}
ONLY_ONE = {"error": "This is the only chatbot this number uses. To stop it, switch the number off."}
NO_ONE = {"error": "This person is not registered on this number."}
CANNOT_NOW = {"error": "This chatbot's records are temporarily unavailable. Nothing was saved. Please try again."}


def declared(programme: str) -> Registers:
    d = next(d for d in programmes.described() if d.programme == programme)
    return d.registers or NOTHING_TO_FILL


def forms(user: dict) -> list[dict]:
    """What to fill in for each programme this staff member registers for."""
    mine = programmes.of_staff(user)
    return [_form(p) for p in programmes.known() if p in mine]


def _sheet(programme: str) -> list[dict]:
    """The sheet staff read out, in each language that has every point of it: a language with one missing
    is left out, never filled in from another."""
    d = next(d for d in programmes.described() if d.programme == programme)
    points = d.registers.sheet if d.registers else ()
    if not points or not d.languages:
        return []
    entries = lines.catalogue(d.languages)
    out = []
    for code in languages.codes():
        said = [[lines.agreed(entries.get(getattr(w, "id", "")), code) for w in point] for point in points]
        if not all(all(point) for point in said):
            continue
        out.append(
            {
                "language": code,
                "name": str(languages.about(code).get("own_name") or languages.name(code)),
                "right_to_left": languages.right_to_left(code),
                "points": [{"heading": heading, "text": text} for heading, text in said],
            }
        )
    return out


def _ask_first(r: Registers) -> list[dict]:
    """What staff read to the family before they agree, in each language it is agreed in."""
    said = zip(languages.codes(), r.ask_first, strict=False)
    return [{"language": c, "right_to_left": languages.right_to_left(c), "text": t} for c, t in said if t]


def _form(programme: str) -> dict:
    r = declared(programme)
    return {
        "programme": programme,
        "name": programmes.name(programme),
        "one": r.one,
        "many": r.many,
        "several": r.several,
        "ask_first": _ask_first(r),
        "study": any(d.study_question for d in programmes.described() if d.programme == programme),
        "sheet": _sheet(programme),
        "slip_line": list(r.slip_line),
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


# ---- finding a number ------------------------------------------------------------------------


def find(store: Any, calls: plug.Calls, user: dict, words: str) -> dict:
    """The numbers in this staff member's programmes that match, newest first: by part of the number
    (written either way), a name or an MR number. No words: those with a code waiting or expired, and
    those registered today. Never more than FOUND_MAX: `more` says there are. `total`:
    every number in their programmes, so an empty list is not read as nobody registered."""
    mine = programmes.of_staff(user)
    words = " ".join((words or "").split())
    if words and len(words) < SHORTEST:
        return {"error": f"Enter at least {SHORTEST} letters or digits."}
    rows = [e for e in store.enrolments() if set((e["programmes"] or "").split(",")) & mine]
    wanted = _matching(store, calls, mine, words, rows) if words else _to_do(store, mine, rows)
    hits = [e for e in rows if e["phone"] in wanted]
    return {
        "numbers": [_found_row(store, calls, mine, e) for e in hits[:FOUND_MAX]],
        "more": len(hits) > FOUND_MAX,
        "total": len(rows),
    }


def _to_do(store: Any, mine: set[str], rows: list[dict]) -> set[str]:
    today = clock.today()
    unused = store.unused_codes(mine)
    return {
        e["phone"]
        for e in rows
        if clock.local(e["created_at"]).date() == today
        or any((e["phone"], p) in unused for p in (e["programmes"] or "").split(","))
    }


def _matching(store: Any, calls: plug.Calls, mine: set[str], words: str, rows: list[dict]) -> set[str]:
    out: set[str] = set()
    digits = "".join(c for c in words if c.isdigit())
    if len(digits) >= SHORTEST:
        # Kept as 92XXXXXXXXXX; staff type 03XX XXXXXXX, or the last digits, which may start with 0.
        local = "92" + digits[1:] if digits.startswith("0") else digits
        out |= {e["phone"] for e in rows if digits in e["phone"] or e["phone"].startswith(local)}
    for p in mine:
        try:
            out |= set(
                calls(p, "find_subjects", words)
                if calls.has(p, "find_subjects")
                else store.phones_of_people(
                    p, [f.id for f in declared(p).fields if f.id == "name" or f.kind == "mr"], words
                )
            )
        except plug.Calls.Failed:
            continue  # found by number still, and by the other chatbots
    return out


def _found_row(store: Any, calls: plug.Calls, mine: set[str], e: dict) -> dict:
    """One line of the list: who, and what needs doing, if anything."""
    phone, names, states = e["phone"], [], set()
    for p in programmes.known():
        if p in mine and p in e["programmes"].split(","):
            for one in _people_or_none(store, calls, p, phone) or []:
                names.append(one["values"].get("name") or programmes.name(p))
                states.add(codes.state(store, p, one["id"]))
    state = acc.state_of(e)
    needs = "off" if state == acc.DISABLED else next((s for s in (codes.EXPIRED, codes.WAITING) if s in states), None)
    return {
        "phone": phone,
        "relation": store.relation_of(phone),
        "registered_at": e["created_at"],
        "names": names,
        "needs": needs,
    }


def of_theirs(store: Any, user: dict, phone: str) -> dict | None:
    """What stops this staff member changing this number (None: nothing): it uses none of the
    chatbots they work in. One not registered at all is left to what is being done to say."""
    has = store.programmes(phone)
    return NOT_YOURS if has and not has & programmes.of_staff(user) else None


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
        store.audit_family_opened(user["username"], phone)
    return {
        "phone": phone,
        "registered": e is not None,
        "state": acc.state_of(e),
        "relation": store.relation_of(phone),
        "language": store.family_language(phone),
        "languages": [{"id": code, "name": languages.name(code)} for code in languages.codes()],
        "registered_by": e["enrolled_by"] if e else "",
        "registered_at": e["created_at"] if e else None,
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
    study: bool = False,
    confirmed: bool = False,
    to_existing: bool = False,
) -> dict:
    """One person for one programme, on a new number or one already registered (which stays open for
    its other programmes: programmes.add_programmes), and their code, to show once. Someone joins a
    number already registered only when staff say so (`to_existing`): a number typed wrong is never
    added to a stranger's family. The family agrees once for each programme; to its study too, or
    not (`study`, kept in the Audit Log: the answer they give on WhatsApp is the one that counts)."""
    if programme not in programmes.of_staff(user):
        return NOT_YOURS
    r = declared(programme)
    phone = normalise_phone(phone)
    has = store.programmes(phone)
    if has and not to_existing:
        return ALREADY if has & programmes.of_staff(user) else ELSEWHERE
    if not agreed and programme not in has:
        return {"error": f"Tick that the family has agreed to {programmes.name(programme)} before registering."}
    if len(phone) < 10:
        return {"error": "Enter the mobile number in full, for example 0300 1234567."}
    if relation and relation not in RELATIONS:
        return {"error": f"Choose who the number belongs to: {', '.join(RELATIONS)}."}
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
        detail=f"{programmes.name(programme)}, agreed at registration"
        + ("" if programme in has else f" (study: {'yes' if study else 'no'})")
        + f" by {user['username']}",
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
    if not store.programmes(phone):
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
    # One turned off for this number (`stop`) is on again with the new code.
    programmes.add_programmes(store, phone, {programme}, by=user["name"])
    store.audit(
        "person_code_issued",
        sender_id=phone,
        subject=person,
        detail=f"{programmes.name(programme)} by {user['username']}",
    )
    return _issue(store, programme, person, phone, user)


def stop(store: Any, user: dict, programme: str, phone: str) -> dict:
    """This number no longer uses this chatbot: its codes not yet used stop working at once
    (store.set_programmes). Its people and their records stay; a new code turns it on again."""
    phone = normalise_phone(phone)
    if programme not in programmes.of_staff(user):
        return NOT_YOURS
    has = store.programmes(phone)
    if programme not in has:
        return NOT_REGISTERED
    if len(has) == 1:
        return ONLY_ONE
    store.set_programmes(phone, has - {programme})
    store.audit(
        "programmes_changed", sender_id=phone, detail=f"{programmes.name(programme)} stopped by {user['username']}"
    )
    return {"ok": True}
