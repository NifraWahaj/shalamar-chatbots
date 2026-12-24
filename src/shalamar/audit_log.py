"""
The Audit Log as staff read it: each entry of the tamper-evident audit trail (store.audit) in
plain words, with who did it, the family and child, a link to the case, and what kind of event
it is, so the page and the CSV export show the same thing.

The platform's own events are named here; each chatbot names its own and words their details, and
names the children (subjects) and cases its entries give by id, through optional hooks called on its
own threads (plug.Calls): `audit_words` (a `Words`), `audit_names(subjects, refs)` and
`audit_details(items)` (the paediatric chatbot's: bots/paediatrics/src/shalamar_paediatrics/audit.py).

The log keeps IDs only (Nifra, 22 Dec 2026). What staff read is looked up as the page is shown:
the family's number (its last four digits) from its id, the child's name, and what an entry said
in words from the family's history ("history:<id>"); "child:<id>", "born:<id>" and
"childmr:<id>" in an entry are a child's name, name and date of birth, and MR number. A family
that has been removed shows as such, never as a blank.

Who a patient is, and what an entry says about them, is shown only to staff with the permission
`read_audit_patients`, and only for families whose programmes they all work in. Everyone else reads
who did what, when, and to which case or family: the case number and a family reference, with the
event's general meaning in place of its details (`withheld`). A chatbot's `audit_details` is then given
no text and no name, and says only what the event means. Nothing is removed from what is stored.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from shalamar import plug, staff_actions

# Each event: its plain name, the filter it belongs to (staff / signin / accounts / families /
# assess / problems), and how it is marked ("warn" amber, "bad" red, or none).
EVENTS: dict[str, tuple] = {
    "case_viewed": ("Opened a case", "staff"),
    "part_viewed": ("Opened a chatbot's own page", "staff"),
    "part_used": ("Used a chatbot's own page", "staff"),
    "checkin_brought_forward": ("Check-in sent early", "staff"),
    "doctor_findings": ("Clinician triage and findings recorded", "staff"),
    "study_exported": ("Case data exported (de-identified)", "accounts"),
    "medicine_started": ("Medicine follow-up started", "staff"),
    "medicine_stopped": ("Medicine follow-up stopped by a doctor", "staff"),
    "medicine_stopped_by_family": ("Family stopped the medicine reminders", "assess"),
    "medicine_answer": ("Family answered a medicine reminder", "assess"),
    "medicine_reaction": ("Reaction to a medicine reported", "problems", "bad"),
    "staff_stopped": ("Chatbot stopped by staff", "staff"),
    "staff_message": ("Staff message sent", "staff"),
    "staff_resumed": ("Chatbot resumed by staff", "staff"),
    "paused_all": ("Chatbot paused for all families", "staff", "warn"),
    "resumed_all": ("Chatbot back on for all families", "staff"),
    "paused_one": ("One chatbot paused for all families", "staff", "warn"),
    "resumed_one": ("One chatbot back on for all families", "staff"),
    "case_taken": ("Doctor took a case", "staff"),
    "case_assigned": ("Case assigned to a doctor", "staff"),
    "case_escalated": ("Case escalated to a senior doctor", "staff", "warn"),
    "case_reviewed": ("Case marked reviewed", "staff"),
    "bot_alert": ("A chatbot raised an alert", "problems", "warn"),
    "send_failed": ("Message could not be delivered", "assess", "bad"),
    "menu_shown": ("Menu shown on the shared number", "assess"),
    "menu_choice": ("Chose a chatbot from the menu", "assess"),
    "programme_not_registered": ("Chose a programme the number is not registered for", "families", "warn"),
    "programme_code_needed": ("Chose a programme whose code the number has not sent", "families", "warn"),
    "emergency_typed": ("Emergency typed by a family", "families", "bad"),
    "urgent_while_code_waits": ("Emergency answered while a new code waits", "families", "bad"),
    "consent_given": ("Consent given", "families"),
    "consent_declined": ("Consent declined", "families", "warn"),
    "study_withdrawn": ("Family withdrawn from the study by staff", "staff", "warn"),
    "login": ("Signed in", "signin"),
    "login_failed": ("Failed sign-in", "signin", "warn"),
    "login_locked": ("Account locked after failed sign-ins", "signin", "bad"),
    "staff_added": ("Staff account added", "accounts"),
    "staff_changed": ("Staff account changed", "accounts"),
    "access_changed": ("Roles and permissions changed", "accounts", "warn"),
    "api_key_made": ("Integration key created", "accounts", "warn"),
    "api_key_revoked": ("Integration key revoked", "accounts", "warn"),
    "code_reissued": ("New access code issued", "families"),
    "access_granted": ("Family sent their code", "families"),
    "access_code_rejected": ("Wrong or expired code sent", "families", "warn"),
    "access_expired": ("Access period ended", "families"),
    "access_disabled": ("Family access switched off", "families"),
    "access_enabled": ("Family access switched on", "families"),
    "logout": ("Signed out", "signin"),
    "announcement_sent": ("Hospital announcement sent", "staff"),
    "language_chosen": ("Family chose a language", "families"),
    "language_switched": ("Family changed their language", "families"),
    "family_number_changed": ("Family's phone number corrected", "families", "warn"),
    "family_forgotten": ("Family and all their records removed", "families", "warn"),
    "programmes_changed": ("Programmes changed for a number", "families"),
    "family_opened": ("Opened a family in the Patient Registry", "families"),
    "person_registered": ("Registered for a chatbot", "families"),
    "person_edited": ("Registered details corrected", "families"),
    "person_code_issued": ("New access code issued for a person", "families"),
    "number_added": ("Number added to a family", "families"),
    "doctor_message": ("Doctor messaged the family", "staff"),
    "doctor_ended": ("Doctor handed the family back to the chatbot", "staff"),
    "alert_seen": ("Alert marked seen", "staff"),
    "delivery_handled": ("Failed WhatsApp messages marked as handled", "staff"),
    "access_denied": ("Message from an unregistered or switched-off number", "families", "warn"),
    "audit_exported": ("Audit Log exported", "accounts"),
    "access_code_locked": ("Codes locked on WhatsApp after wrong codes", "families", "bad"),
}
CATEGORIES = {
    "staff": "Staff actions on conversations",
    "signin": "Sign-ins",
    "accounts": "Staff accounts",
    "families": "Registration and access",
    "assess": "Assessments",
    "problems": "Problems",
}


@dataclass(frozen=True)
class Words:
    """A chatbot's own events: each one's plain name, filter (CATEGORIES) and mark, as EVENTS; and
    those a family's own messages cause."""

    events: Mapping[str, tuple] = field(default_factory=dict)
    family_events: frozenset[str] = frozenset()


def describe(action: str, events: Mapping[str, tuple] | None = None) -> dict:
    """An event's plain name, filter and mark; unknown events get their own name, uncategorised."""
    label, category, *severity = (events or EVENTS).get(action, (action.replace("_", " ").capitalize(), "other"))
    return {"label": label, "category": category, "severity": severity[0] if severity else ""}


# Events a family's own messages cause (as opposed to staff, or the chatbot itself).
FAMILY_EVENTS = {
    "access_granted",
    "access_code_rejected",
    "access_denied",
    "consent_given",
    "consent_declined",
    "menu_shown",
    "menu_choice",
    "programme_not_registered",
    "programme_code_needed",
    "emergency_typed",
    "urgent_while_code_waits",
    "access_code_locked",
    "medicine_answer",
    "medicine_stopped_by_family",
    "medicine_reaction",
}
# An internal id in an entry (a chatbot's own id for a case): never shown, and a link to the case.
_AID = re.compile(r"\b[0-9a-f]{32}\b")
_HISTORY = re.compile(r"\bhistory:(\d+)")
_CHILD = re.compile(r"\b(child|born|childmr):([0-9a-f-]{32,36})")
REMOVED_FAMILY = "Removed family"
REMOVED_WORDS = "(removed with the family)"
REMOVED_CHILD = "a removed patient"
CASE_REMOVED = "Case removed"
# An entry about a case, by its case number and programme (IDs only, step 5).
_BY_NUMBER = re.compile(r"^([A-Z]{1,3}-\d{4,}) ([a-z][a-z0-9_]*)\b ?")
CASE_WORDS = {
    "case_viewed": "Opened case {case} ({programme})",
    "part_used": "Used a chatbot's own page on case {case} ({programme})",
    "checkin_brought_forward": "Check-in for case {case} sent now instead of on its due day ({programme})",
    "doctor_findings": "Clinician triage for case {case} ({programme})",
    **dict.fromkeys(
        ("medicine_started", "medicine_stopped", "medicine_stopped_by_family", "medicine_answer", "medicine_reaction"),
        "Case {case} ({programme})",
    ),
    "case_taken": "Took case {case} ({programme})",
    "case_reviewed": "Marked case {case} reviewed ({programme})",
    "bot_alert": "Chatbot raised an alert on case {case} ({programme})",
}
NOT_REGISTERED = "Not registered"
WITHHELD = "Patient details hidden"
# The kinds of event that can be about a patient whatever else the entry says; an event of a kind the
# platform does not know counts as one.
_ABOUT_PATIENTS = {"families", "assess", "problems", "other"}


LEGACY_FIELDS = {"['active']": "switched on or off", "['role']": "role changed"}


# What an entry means, for the entries whose own detail says nothing more.
DEFAULT_DETAIL = {
    "login": "signed in to the staff pages",
    "logout": "signed out of the staff pages",
    "login_locked": "5 wrong passwords: account locked for 15 minutes",
    "case_viewed": "opened {child}'s case: conversation, result and reasons",
    "access_granted": "code accepted on WhatsApp: access granted",
    "access_code_rejected": "wrong or expired code sent on WhatsApp",
    "access_denied": "WhatsApp number not registered or switched off: given Shalamar's number",
    "access_expired": "access period ended",
    "access_disabled": "this number can no longer use the chatbot",
    "access_enabled": "this number can use the chatbot again",
    "code_reissued": "new one-time code given for this number",
    "consent_given": "consent given on WhatsApp",
    "consent_declined": "consent declined: no questions asked, given Shalamar's number",
    "study_withdrawn": "withdrawn from the study at the family's request: no more messages, left out of the study export",
    "menu_shown": "the menu of chatbots was sent",
    "menu_choice": "chose a chatbot from the menu",
    "programme_not_registered": "chose a programme this number is not registered for: told to register at the desk",
    "programme_code_needed": "chose a programme whose code this number has not sent: asked for its code",
    "emergency_typed": "wrote an emergency: answered at once, and staff alerted",
    "urgent_while_code_waits": "wrote an emergency while a new code waits: the chatbot answered it",
    "case_taken": "took {child}'s case",
    "case_reviewed": "marked {child}'s case reviewed",
    "staff_resumed": "the chatbot answers this family again",
    "doctor_message": "message sent on WhatsApp under the doctor's name; replies go to the doctor for 15 minutes",
    "doctor_ended": "the family's replies go back to the chatbot",
    "alert_seen": "alerts marked as seen",
    "access_code_locked": "5 wrong codes: this number cannot send another code for 15 minutes",
}

# The details above say "on WhatsApp"; an entry from the families' web app (channel "app") says
# where it really happened.
_CHANNEL_WORDS = {"app": (("on WhatsApp", "in the web app"), ("WhatsApp number", "Number"))}


def _readable(action: str, text: str, child: str, staff_messages: Mapping[str, str]) -> str:
    """A platform entry's detail in plain words: no internal ids, no repeats of the other columns.
    Never empty: an entry with nothing more of its own says what it means."""
    out = _plain(action, text, child, staff_messages)
    if not out and action in DEFAULT_DETAIL:
        out = DEFAULT_DETAIL[action].format(child=child or "the patient")
    return out[:1].upper() + out[1:] if out else out


def _plain(action: str, text: str, child: str, staff_messages: Mapping[str, str]) -> str:
    STAFF_MSG = staff_messages
    if action in ("login", "logout", "login_locked"):
        return ""  # the person is in the Who column
    if action == "login_failed":
        return f"username tried: {text}" if text else ""
    if action in ("staff_stopped", "staff_message"):
        m = re.search(r"\b(?:sent )?(\w+)$", text)
        if "silently" in text:
            return "no other message sent"
        if m and m.group(1) in STAFF_MSG:
            return f"message: \u201c{STAFF_MSG[m.group(1)]}\u201d"
    if action == "access_granted" and text:
        return f"code accepted on WhatsApp: access granted ({text if text.upper().startswith('MR') else 'MR ' + text})"
    if action == "alert_seen":
        m = re.match(r"(\w+) \((\d+)\)", text)
        if m:
            return "all alerts" if m.group(1) == "all" else f"alert {m.group(1)}"
    if action == "staff_added":
        m = re.match(r"(\S+) as (.+?) by \S+(?: \(job title: (.+)\))?$", text)
        if m:
            return f"account {m.group(1)}, as {m.group(2)}" + (f" ({m.group(3)})" if m.group(3) else "")
    if action == "staff_changed":
        for raw, plain in LEGACY_FIELDS.items():
            text = text.replace(raw, plain)
        if "password_hash" in text:
            text = re.sub(r"\[.*password_hash.*\]", "password reset", text)
    return tidy(text, child)


def tidy(text: str, child: str = "") -> str:
    """An entry's own words, tidied: nothing when they only repeat the Child column, single
    spaces, no stray punctuation at the ends. For chatbots' wording too."""
    if child and text.strip() == child:
        return ""
    # "1 children, 1 numbers" in entries written before the wording was fixed.
    text = re.sub(r"\b1 (number|child|assessment)(?:ren|s)\b", r"1 \1", text)
    return re.sub(r"\s{2,}", " ", text).strip(" :,")


def family_reference(home: str) -> str:
    """A family in the log by the start of its id, which says nothing about who they are."""
    return f"Family {home[:8].upper()}"


def rows(
    store,
    calls: plug.Calls,
    start: str | None = None,
    end: str | None = None,
    limit: int = 5000,
    *,
    patients_of: Collection[str] | None = None,
) -> list[dict]:
    """The audit trail, newest first, made readable: who did it, which family and
    child, the case, and the details without internal ids. Each chatbot's own entries
    are named and worded by it, and the children and cases they give by id named by it.
    `patients_of`: the programmes whose patients the reader may see by name (all, if not given)."""
    from shalamar import cases as case_ids
    from shalamar import programmes

    names = {r["username"]: r["name"] for r in store.db.execute("SELECT username, name FROM staff")}
    known = programmes.known()
    staff_messages = {m["id"]: m["label"] for d in programmes.described() for m in d.staff_messages}
    own = {p: w for p in known if isinstance(w := calls.attribute(p, "audit_words"), Words)}
    events = {**EVENTS, **{a: v for w in own.values() for a, v in w.events.items()}}
    family_events = FAMILY_EVENTS | {a for w in own.values() for a in w.family_events}
    owner = {a: p for p, w in own.items() for a in w.events}
    homes: dict[str, str] = {}
    blank: list[int] = []  # the entries whose details are withheld
    everyone = patients_of is None or set(known) <= set(patients_of)
    used: dict[str, set[str]] = {}

    def family_number(home: str) -> str:
        if home not in homes:
            phones = store.family_phones(home)
            homes[home] = staff_actions.who("phone", phones[0]["phone"]) if phones else REMOVED_FAMILY
        return homes[home]

    def withheld(r, detail: str, numbered, of_case: bool) -> bool:
        """Whether the entry is about a patient this reader may not see by name."""
        if everyone:
            return False
        about = (
            r["family"] or r["subject"] or r["channel"] or r["sender_id"] or numbered or of_case
            or r["action"] in owner or _CHILD.search(detail) or _HISTORY.search(r["detail"] or "")
            or describe(r["action"], events)["category"] in _ABOUT_PATIENTS
        )  # fmt: skip
        if not about:
            return False
        if numbered:
            of = {numbered[2]}
        elif r["action"] in owner:
            of = {owner[r["action"]]}
        else:
            home = r["family"]
            if home not in used:
                phones = store.family_phones(home) if home else []
                used[home] = set().union(*(store.programmes(p["phone"]) for p in phones))
            of = used[home]
        return not of or not of <= set(patients_of or ())

    entries = store.audit_between(start, end, min(limit, 10000))
    kept = store.history_words([int(m) for r in entries for m in _HISTORY.findall(r["detail"] or "")])
    # Numbers removed before the log kept IDs only: their entries still name the number.
    removed = {
        r[0]
        for r in store.db.execute(
            "SELECT DISTINCT sender_id FROM audit WHERE action='family_forgotten' AND sender_id<>''"
        )
        if store.enrolment(r[0]) is None
    }
    # First each entry's ids: the children it names, its case (by number, or by a chatbot's own id).
    found: dict[str, Any] = {}
    staged = []
    for r in entries:
        detail = _HISTORY.sub(lambda m: kept.get(int(m[1]), REMOVED_WORDS), r["detail"] or "")
        numbered = _BY_NUMBER.match(detail) if r["action"] in CASE_WORDS else None
        if numbered and numbered[1] not in found:
            found[numbered[1]] = case_ids.resolve(store, calls, numbered[1])
        case = found.get(numbered[1]) if numbered else None
        # The case's own id, for the chatbots that name who their cases are about.
        ref = (case.ref if case and case.programme in _naming(calls) else None) if numbered else None
        if not numbered:
            ref = (_AID.search(detail) or [None])[0]
        staged.append((r, detail, numbered, case, ref))
    subjects = [r["subject"] for r, *_ in staged if r["subject"]]
    subjects += [m[2] for _, detail, *_ in staged for m in _CHILD.finditer(detail)]
    refs = [ref for *_, ref in staged if ref]
    kids, checks, case_numbers = _names(store, calls, subjects, refs)
    for person in store.people_by_id([s for s in set(subjects) if s not in kids]):
        kids[person["id"]] = {"name": person["values"].get("name", ""), "dob": "", "mr": ""}

    def child_token(m) -> str:
        k = kids.get(m[2])
        if k is None:
            return "removed" if m[1] == "childmr" else REMOVED_CHILD
        if m[1] == "born":
            return f"{k['name']} {k['dob']}".strip()
        return k["mr"] if m[1] == "childmr" else k["name"]

    def child_name(cid: str | None) -> str:
        return kids[cid]["name"] if cid and cid in kids else ""

    out: list[dict] = []
    theirs: dict[str, list[tuple[int, tuple[str, str, str]]]] = {}
    for r, detail, numbered, case, ref in staged:
        detail = _CHILD.sub(child_token, detail)
        link = ""
        if numbered:
            # "<case number> <programme> ...": the case by its number, and who it is about.
            link = numbered[1] if case else ""
            detail = detail[numbered.end() :]
        child = child_name(r["subject"]) or (child_name(checks.get(ref)) if ref else "")
        if not child and ((ref and ref not in checks) or (numbered and not link)):
            child = CASE_REMOVED  # its case went with a removed family
        if hidden := withheld(r, detail, numbered, bool(ref and ref in checks)):
            blank.append(len(out))
            child, detail = child if child == CASE_REMOVED else "", ""
        text = _AID.sub("", detail)
        text = re.sub(r"\s*\bby [A-Za-z0-9._]+$", "", text)  # shown in the Who column
        actor = r["actor"] or ""
        for name in {actor, names.get(actor, "")} - {""}:
            text = text.replace(f" by {name}", " ").replace(f"by {name}", "")  # shown in the Who column
        if numbered:
            said = CASE_WORDS[r["action"]].format(case=numbered[1], programme=programmes.name(numbered[2]))
            rest = text.strip(" :,")
            text = f"{said}: {rest}" if rest else said
        elif r["action"] in owner:
            theirs.setdefault(owner[r["action"]], []).append((len(out), (r["action"], text.strip(), child)))
        else:
            text = _readable(r["action"], text.strip(), child, staff_messages)
        chatbot = "Web app chatbot" if r["channel"] == "app" else "WhatsApp chatbot"
        who = names.get(actor, actor) if actor else ("Family" if r["action"] in family_events else chatbot)
        by = "staff" if actor else ("family" if r["action"] in family_events else "system")
        if r["action"] == "login_failed" and not actor:
            who, by = "Unknown", "staff"  # a sign-in attempt is a staff-side security event
        out.append(
            {
                "id": r["id"],
                "at": r["at"],
                "action": r["action"],
                **describe(r["action"], events),
                "who": who,
                "by": by,
                "family": _who_was(r, removed, hidden) if hidden or not r["family"] else family_number(r["family"]),
                "reference": family_reference(r["family"]) if r["family"] else "",
                "child": child,
                "case": link or case_numbers.get(ref or "", ""),
                "detail": text,
            }
        )
    for programme, items in theirs.items():
        worded = _worded(calls, programme, [item for _, item in items])
        for (i, (_, words, named)), given in zip(items, worded, strict=True):
            out[i]["detail"] = _readable("", words, named, {}) if given is None else given
    for i in blank:
        out[i]["detail"] = out[i]["detail"] or WITHHELD
    for (r, *_), e in zip(staged, out, strict=True):
        for said, meant in _CHANNEL_WORDS.get(r["channel"] or "", ()):
            e["detail"] = e["detail"].replace(said, meant)
    return out


def _naming(calls: plug.Calls) -> set[str]:
    """The programmes whose chatbots name who their cases are about (`audit_names`)."""
    from shalamar import programmes

    return {p for p in programmes.known() if calls.has(p, "audit_names")}


def _names(store, calls: plug.Calls, subjects: list[str], refs: list[str]) -> tuple[dict, dict, dict[str, str]]:
    """The subjects (children) and cases the entries give by id, as their chatbots name them: one
    call to each chatbot that names them; and those cases' numbers. A chatbot
    that fails names none (they show as removed)."""
    from shalamar import cases as case_ids

    kids: dict[str, dict] = {}
    checks: dict[str, str] = {}
    case_numbers: dict[str, str] = {}
    for programme in sorted(_naming(calls)):
        try:
            got = calls(programme, "audit_names", list(dict.fromkeys(subjects)), list(dict.fromkeys(refs))) or {}
        except plug.Calls.Failed:
            continue
        kids.update(got.get("subjects") or {})
        found = got.get("cases") or {}
        checks.update(found)
        case_numbers.update(case_ids.numbers(store, programme, list(found)))
    return kids, checks, case_numbers


def _worded(calls: plug.Calls, programme: str, items: list[tuple[str, str, str]]) -> list[str | None]:
    """A chatbot's entries' details in its own words, in one call; None for each if it fails."""
    if not calls.has(programme, "audit_details"):
        return [None] * len(items)
    try:
        said = list(calls(programme, "audit_details", items) or [])
    except plug.Calls.Failed:
        return [None] * len(items)
    return [str(x) for x in said] if len(said) == len(items) else [None] * len(items)


def _who_was(r, removed: set[str], hidden: bool = False) -> str:
    """The family of an entry with no family id: by its number, from before the log kept IDs
    only; or a number that belongs to no family (it wrote on WhatsApp but is not registered).
    `hidden`: without the digits of any number."""
    if hidden and (r["family"] or (r["sender_id"] and r["sender_id"] not in removed)):
        return ""
    if not r["sender_id"]:
        return NOT_REGISTERED if r["channel"] else ""
    return REMOVED_FAMILY if r["sender_id"] in removed else staff_actions.who(r["channel"], r["sender_id"])


def matching(entries: list[dict], *, tab: str = "", category: str = "", who: str = "", q: str = "") -> list[dict]:
    """The entries a staff member asked for. `tab`: "staff" (staff actions), "other" (families
    and the chatbot) or "" (all); `q` searches the details, family, child, case, person and event."""
    q = q.strip().lower()
    out = []
    for e in entries:
        if (tab == "staff" and e["by"] != "staff") or (tab == "other" and e["by"] == "staff"):
            continue
        if (category and e["category"] != category) or (who and e["who"] != who):
            continue
        if q and not any(
            q in (e[k] or "").lower() for k in ("detail", "family", "reference", "child", "case", "who", "label")
        ):
            continue
        out.append(e)
    return out


def plain_text(value: object) -> str:
    """A value a spreadsheet will show rather than run.

    Excel and Numbers treat a cell starting with = + - @ as a formula, and quoting it does not
    stop them. Some of what goes in this file is typed by whoever is at the keyboard and not
    signed in yet - a failed sign-in records the username that was tried - so an administrator
    opening the export could be made to run something. A leading apostrophe is the spreadsheets'
    own way of saying "this is text"; it is not shown in the cell.
    """
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(entries: list[dict]) -> str:
    """The entries as a spreadsheet; the byte-order mark lets Excel read the Urdu names right."""
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writerow(["When", "Who", "What", "Patient", "Case", "Family", "Family reference", "Details", "Entry"])
    for e in entries:
        row = (e["at"], e["who"], e["label"], e["child"], e["case"], e["family"], e["reference"], e["detail"], e["id"])
        w.writerow([plain_text(v) for v in row])
    return "\ufeff" + buf.getvalue()
