"""
The Audit Log as staff read it: each entry of the tamper-evident audit trail (store.audit) in
plain words, with who did it, the family and child, a link to the case, and what kind of event
it is, so the page and the CSV export show the same thing.

The log keeps IDs only (Nifra, 22 Dec 2026). What staff read is looked up as the page is shown:
the family's number (its last four digits) from its id, the child's name, and what an entry said
in words from the family's history ("history:<id>"); "child:<id>", "born:<id>" and
"childmr:<id>" in an entry are a child's name, name and date of birth, and MR number. A family
that has been removed shows as such, never as a blank.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from shalamar import staff_actions

# Each event: its plain name, the filter it belongs to (staff / signin / accounts / families /
# assess / problems), and how it is marked ("warn" amber, "bad" red, or none).
EVENTS: dict[str, tuple] = {
    "case_viewed": ("Opened a case", "staff"),
    "staff_stopped": ("Chatbot stopped by staff", "staff"),
    "staff_message": ("Staff message sent", "staff"),
    "staff_resumed": ("Chatbot resumed by staff", "staff"),
    "paused_all": ("Chatbot paused for all families", "staff", "warn"),
    "resumed_all": ("Chatbot back on for all families", "staff"),
    "case_taken": ("Doctor took a case", "staff"),
    "case_assigned": ("Case assigned to a doctor", "staff"),
    "case_escalated": ("Case escalated to a senior doctor", "staff", "warn"),
    "case_reviewed": ("Case marked reviewed", "staff"),
    "bot_alert": ("A chatbot raised an alert", "problems", "warn"),
    "doctor_findings": ("Clinician triage and findings recorded", "staff"),
    "medicine_started": ("Medicine follow-up started", "staff"),
    "medicine_stopped": ("Medicine follow-up stopped by a doctor", "staff"),
    "medicine_stopped_by_family": ("Family stopped the medicine reminders", "assess"),
    "medicine_answer": ("Family answered a medicine reminder", "assess"),
    "medicine_reaction": ("Reaction to a medicine reported", "problems", "bad"),
    "send_failed": ("Message could not be delivered", "assess", "bad"),
    "cannot_attend": ("Family said they cannot come", "assess"),
    "menu_shown": ("Menu shown on the shared number", "assess"),
    "menu_choice": ("Chose a chatbot from the menu", "assess"),
    "programme_not_registered": ("Chose a programme the number is not registered for", "families", "warn"),
    "profile": ("Child profile given by the family", "assess"),
    "profile_started": ("Family opened the child profile", "assess"),
    "consent_given": ("Consent given", "families"),
    "consent_declined": ("Consent declined", "families", "warn"),
    "child_not_on_record": ("Child not on record: told to come in", "families"),
    "login": ("Signed in", "signin"),
    "login_failed": ("Failed sign-in", "signin", "warn"),
    "login_locked": ("Account locked after failed sign-ins", "signin", "bad"),
    "staff_added": ("Staff account added", "accounts"),
    "staff_changed": ("Staff account changed", "accounts"),
    "access_changed": ("Roles and permissions changed", "accounts", "warn"),
    "registered_child": ("Child added", "families"),
    "code_reissued": ("New access code issued", "families"),
    "access_granted": ("Family sent their code", "families"),
    "access_code_rejected": ("Wrong or expired code sent", "families", "warn"),
    "access_expired": ("Access period ended", "families"),
    "access_disabled": ("Family access switched off", "families"),
    "access_enabled": ("Family access switched on", "families"),
    "started_assessment": ("Assessment started", "assess"),
    "completed_assessment": ("Assessment finished", "assess"),
    "immunisation": ("Vaccine question answered", "assess"),
    "outcome_changed": ("Outcome changed after a correction", "assess", "warn"),
    "switched_child": ("Switched to another child mid-check", "assess"),
    "reading_failed": ("Reading a message timed out", "problems", "warn"),
    "logout": ("Signed out", "signin"),
    "checkin_sent": ("Check-in sent", "assess"),
    "checkin_answered": ("Check-in answered", "assess"),
    "checkin_staff_call": ("Check-in could not be sent: phone the family", "problems", "warn"),
    "checkin_unanswered": ("Check-in not answered", "problems", "warn"),
    "checkin_brought_forward": ("Check-in sent early", "staff"),
    "rechecked_mention": ("Parent asked again: mentioned a symptom, then said no", "assess"),
    "answer_changed": ("Answer changed after a later message", "assess", "warn"),
    "child_edited": ("Child details corrected", "families"),
    "announcement_sent": ("Hospital announcement sent", "staff"),
    "language_chosen": ("Family chose a language", "families"),
    "language_switched": ("Family changed their language", "families"),
    "family_number_changed": ("Family's phone number corrected", "families", "warn"),
    "child_code_issued": ("New code issued for a child", "families"),
    "child_code_accepted": ("Family sent a child's code", "families"),
    "child_mr_added": ("MR number added to a child", "families"),
    "child_mr_removed": ("MR number removed from a child", "families"),
    "child_linked": ("Child marked as the same child as another record", "families", "warn"),
    "child_unlinked": ("Same-child link removed", "families"),
    "family_forgotten": ("Family and all their records removed", "families", "warn"),
    "enrolled": ("Family registered", "families"),
    "parent_agreed_at_registration": ("Parent agreed at registration", "families"),
    "programmes_changed": ("Programmes changed for a number", "families"),
    "number_added": ("Number added to a family", "families"),
    "off_topic": ("First message not about the child: asked again", "assess"),
    "doctor_message": ("Doctor messaged the family", "staff"),
    "doctor_ended": ("Doctor handed the family back to the chatbot", "staff"),
    "alert_seen": ("Alert marked seen", "staff"),
    "duplicate_overridden": ("Possible duplicate child registered anyway", "families", "warn"),
    "delivery_handled": ("Failed WhatsApp messages marked as handled", "staff"),
    "picture_shown": ("Family asked to see a picture", "assess"),
    "profile_reminder": ("Profile reminder sent (about 23 hours later)", "assess"),
    "not_measured": ("Temperature could not be measured", "assess"),
    "picture_after_unsure": ('Picture shown after "not sure"', "assess"),
    "access_denied": ("Message from an unregistered or switched-off number", "families", "warn"),
    "emergency_bypass": ("Emergency answered for an unregistered number", "problems", "bad"),
    "injury_emergency": ("Injury in the first message: sent to emergency", "assess", "bad"),
    "answer_undone": ("Parent went back to change an answer", "assess"),
    "restarted": ("Parent started again", "assess"),
    "resume_offered": ("Offered to carry on an unfinished assessment", "assess"),
    "resumed": ("Parent carried on", "assess"),
    "resume_declined": ("Parent chose to start again", "assess"),
    "out_of_scope_adult": ("Adult asking about themselves", "assess", "warn"),
    "audit_exported": ("Audit Log exported", "accounts"),
    "study_exported": ("Case data exported (de-identified)", "accounts"),
    "app_signin_locked": ("Web app sign-in locked after wrong codes", "families", "bad"),
    "access_code_locked": ("Codes locked on WhatsApp after wrong codes", "families", "bad"),
    "app_signed_out": ("Family signed out of the web app", "families"),
    "app_notifications_on": ("Family turned on the web app's notifications", "families"),
    "app_notifications_off": ("Family turned off the web app's notifications", "families"),
}
CATEGORIES = {
    "staff": "Staff actions on conversations",
    "signin": "Sign-ins",
    "accounts": "Staff accounts",
    "families": "Registration and access",
    "assess": "Assessments",
    "problems": "Problems",
}


def describe(action: str) -> dict:
    """An event's plain name, filter and mark; unknown events get their own name, uncategorised."""
    label, category, *severity = EVENTS.get(action, (action.replace("_", " ").capitalize(), "other"))
    return {"label": label, "category": category, "severity": severity[0] if severity else ""}


@dataclass(frozen=True)
class _Names:
    signs: dict
    staff_messages: dict


# Events a family's own messages cause (as opposed to staff, or the chatbot itself).
FAMILY_EVENTS = {
    "access_granted",
    "switched_child",
    "access_code_rejected",
    "access_denied",
    "consent_given",
    "consent_declined",
    "started_assessment",
    "immunisation",
    "cannot_attend",
    "menu_shown",
    "menu_choice",
    "programme_not_registered",
    "answer_undone",
    "restarted",
    "resume_offered",
    "resumed",
    "resume_declined",
    "off_topic",
    "profile",
    "profile_started",
    "picture_shown",
    "picture_after_unsure",
    "not_measured",
    "medicine_answer",
    "medicine_stopped_by_family",
    "medicine_reaction",
    "out_of_scope_adult",
    "emergency_bypass",
    "injury_emergency",
    "checkin_answered",
    "child_not_on_record",
    "rechecked_mention",
    "app_signin_locked",
    "access_code_locked",
    "app_signed_out",
    "app_notifications_on",
    "app_notifications_off",
}
OUTCOME = {"pink": "Emergency now", "yellow": "Seen at Shalamar OPD today", "green": "Care at home"}
_AID = re.compile(r"\b[0-9a-f]{32}\b")
_HISTORY = re.compile(r"\bhistory:(\d+)")
_CHILD = re.compile(r"\b(child|born|childmr):([0-9a-f-]{32,36})")
REMOVED_FAMILY = "Removed family"
REMOVED_WORDS = "(removed with the family)"
REMOVED_CHILD = "a removed child"
CASE_REMOVED = "Case removed"
# An entry about a case, by its case number and programme (IDs only, step 5).
_BY_NUMBER = re.compile(r"^([A-Z]{1,3}-\d{4,}) ([a-z][a-z0-9_]*)\b ?")
CASE_WORDS = {
    "case_viewed": "Opened case {case} ({programme})",
    "case_taken": "Took case {case} ({programme})",
    "case_reviewed": "Marked case {case} reviewed ({programme})",
    "bot_alert": "Chatbot raised an alert on case {case} ({programme})",
}
NOT_REGISTERED = "Not registered"


CHECKIN_RESULT = {"green": "getting better", "yellow": "should be seen today", "pink": "emergency"}
STAGE_NAMES = {
    "identify": "while choosing the child",
    "opening": "before describing the problem",
    "asking": "during the questions",
    "naming": "while adding a child",
    "consent": "at the consent step",
}
LEGACY_FIELDS = {"['active']": "switched on or off", "['role']": "role changed"}


# What an entry means, for the entries whose own detail says nothing more.
DEFAULT_DETAIL = {
    "login": "signed in to the staff pages",
    "logout": "signed out of the staff pages",
    "login_locked": "5 wrong passwords: account locked for 15 minutes",
    "case_viewed": "opened {child}'s case: conversation, result and reasons",
    "started_assessment": "new check started on WhatsApp",
    "checkin_sent": "check-in questions sent on WhatsApp",
    "checkin_staff_call": "over 24 hours since the family last wrote: phone them",
    "checkin_unanswered": "no reply within 24 hours: phone the family",
    "checkin_brought_forward": "check-in sent now instead of on its due day",
    "access_granted": "code accepted on WhatsApp: access granted",
    "access_code_rejected": "wrong or expired code sent on WhatsApp",
    "access_denied": "WhatsApp number not registered or switched off: given Shalamar's number",
    "access_expired": "access period ended",
    "access_disabled": "this number can no longer use the chatbot",
    "access_enabled": "this number can use the chatbot again",
    "code_reissued": "new one-time code given for this number",
    "consent_given": "consent given on WhatsApp",
    "consent_declined": "consent declined: no questions asked, given Shalamar's number",
    "emergency_bypass": "emergency words on WhatsApp: told to call 1122 or go to Shalamar emergency now",
    "injury_emergency": "an injury, burn, bite, poisoning or swallowed object: told to go to Shalamar emergency now",
    "cannot_attend": "family unable to attend Shalamar: given the interim care steps",
    "menu_shown": "the menu of chatbots was sent",
    "menu_choice": "chose a chatbot from the menu",
    "programme_not_registered": "chose a programme this number is not registered for: told to register at the desk",
    "off_topic": "first message did not describe the child's illness: asked once more",
    "resume_offered": "earlier check left unfinished: asked to carry on or start again",
    "resumed": "carried on with the earlier check",
    "resume_declined": "chose to start a new check",
    "profile_started": "began the child's profile for the doctor",
    "profile": "child's profile saved for the doctor",
    "case_taken": "took {child}'s case",
    "case_reviewed": "marked {child}'s case reviewed",
    "doctor_findings": "recorded the clinician triage and findings for {child}'s check",
    "staff_resumed": "the chatbot answers this family again",
    "doctor_message": "message sent on WhatsApp under the doctor's name; replies go to the doctor for 15 minutes",
    "doctor_ended": "the family's replies go back to the chatbot",
    "alert_seen": "alerts marked as seen",
    "registered_child": "{child} added to the family's record",
    "immunisation": "vaccine question answered",
    "picture_shown": "picture sent on WhatsApp",
    "picture_after_unsure": "picture sent after \u201cnot sure\u201d",
    "not_measured": "temperature could not be measured",
    "app_signin_locked": "5 wrong codes: this number's web app sign-in locked for 15 minutes",
    "access_code_locked": "5 wrong codes: this number cannot send another code for 15 minutes",
    "app_signed_out": "signed out of the web app",
    "app_notifications_on": "notifications allowed on a phone or computer",
    "app_notifications_off": "notifications turned off on a phone or computer",
}

# The details above say "on WhatsApp"; an entry from the families' web app (channel "app") says
# where it really happened.
_CHANNEL_WORDS = {"app": (("on WhatsApp", "in the web app"), ("WhatsApp number", "Number"))}


def _readable(action: str, text: str, child: str, names: _Names) -> str:
    """An entry's detail in plain words: no internal ids, no repeats of the other columns.
    Never empty: an entry with nothing more of its own says what it means."""
    out = _plain(action, text, child, names)
    if not out and action in DEFAULT_DETAIL:
        out = DEFAULT_DETAIL[action].format(child=child or "the child")
    return out[:1].upper() + out[1:] if out else out


def _plain(action: str, text: str, child: str, names: _Names) -> str:
    SIGN_NAMES, STAFF_MSG = names.signs, names.staff_messages
    if action == "completed_assessment":
        return OUTCOME.get(text, text)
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
    if action == "checkin_answered":
        return CHECKIN_RESULT.get(text, text)
    if action == "doctor_findings":
        # Stored as "<old>-><new>", "-" for none: show the doctor's triage in words.
        m = re.search(r"(\S*)->(\S+)\s*$", text)
        if m:
            old, new = (OUTCOME.get(v, "") if v != "-" else "" for v in m.groups())
            if not new:
                return "clinician triage cleared" if old else "findings recorded"
            return f"clinician triage: {new}" + (f" (was {old})" if old and old != new else "")
    if action == "restarted":
        return "started a new check " + STAGE_NAMES.get(text, "part-way")
    if action == "answer_undone":
        m = re.match(r"(\w+)=(.*)", text)
        if m:
            was = {"true": "yes", "false": "no", "null": "not sure"}.get(m.group(2), m.group(2))
            return f"typed \u201cgo back\u201d to change: {SIGN_NAMES.get(m.group(1), m.group(1).replace('_', ' '))} (was {was})"
    if action == "outcome_changed":
        m = re.match(r"(\w+)->(\w+)", text)
        if m:
            return f"result changed after a correction: {OUTCOME.get(m.group(1), m.group(1))} to {OUTCOME.get(m.group(2), m.group(2))}"
    if action == "rechecked_mention":
        m = re.match(r"(\w+) '(.*)'", text)
        if m:
            return f"asked again about {SIGN_NAMES.get(m.group(1), m.group(1).replace('_', ' '))} (the parent wrote \u201c{m.group(2)}\u201d)"
    if action == "access_granted" and text:
        return f"code accepted on WhatsApp: access granted ({text if text.upper().startswith('MR') else 'MR ' + text})"
    if action == "immunisation":
        return {"True": "vaccines up to date", "False": "vaccines behind", "None": "not sure"}.get(text, text)
    if action in ("picture_shown", "picture_after_unsure", "not_measured"):
        return SIGN_NAMES.get(text, text.replace("_", " "))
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
    if child and text.strip() == child:
        return ""
    # "1 children, 1 numbers" in entries written before the wording was fixed.
    text = re.sub(r"\b1 (number|child|assessment)(?:ren|s)\b", r"1 \1", text)
    return re.sub(r"\s{2,}", " ", text).strip(" :,")


def rows(store, engine, start: str | None = None, end: str | None = None, limit: int = 5000) -> list[dict]:
    """The audit trail, newest first, made readable: who did it, which family and
    child, a link to the case, and the details without internal ids."""
    names = {r["username"]: r["name"] for r in store.db.execute("SELECT username, name FROM staff")}
    wording = _Names(
        signs=engine.rules.get("display", {}).get("signs", {}),
        staff_messages={m["id"]: m["label"] for m in engine.rules.get("staff_messages", [])},
    )
    kids, cases, homes = {}, {}, {}

    def child_name(cid):
        if cid and cid not in kids:
            k = store.get_child(cid)
            kids[cid] = k.label if k else ""
        return kids.get(cid, "")

    def child_token(m) -> str:
        k = store.get_child(m[2])
        if k is None:
            return "removed" if m[1] == "childmr" else REMOVED_CHILD
        if m[1] == "born":
            return f"{k.label} {k.dob or ''}".strip()
        if m[1] == "childmr":
            return k.emr_id or k.id
        return k.label

    def family_number(home: str) -> str:
        if home not in homes:
            phones = store.family_phones(home)
            homes[home] = staff_actions.who("phone", phones[0]["phone"]) if phones else REMOVED_FAMILY
        return homes[home]

    def case_child(aid):
        if aid not in cases:
            r = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (aid,)).fetchone()
            cases[aid] = r["child_id"] if r else ""
        return cases[aid]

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
    out = []
    from shalamar import cases as case_ids
    from shalamar import programmes

    for r in entries:
        detail = _HISTORY.sub(lambda m: kept.get(int(m[1]), REMOVED_WORDS), r["detail"] or "")
        detail = _CHILD.sub(child_token, detail)
        numbered = _BY_NUMBER.match(detail) if r["action"] in CASE_WORDS else None
        link = ""
        if numbered:
            # "<case number> <programme> ...": the case by its number; a paediatric one's child.
            found = case_ids.resolve(store, numbered[1])
            aid = found.ref if found and found.programme == programmes.PAEDIATRICS else None
            link = numbered[1] if found else ""
            detail = detail[numbered.end() :]
        else:
            aid = (_AID.search(detail) or [None])[0]
        child = child_name(r["child_id"]) or (child_name(case_child(aid)) if aid else "")
        if not child and ((aid and not case_child(aid)) or (numbered and not link)):
            child = CASE_REMOVED  # its check went with a removed family
        text = _AID.sub("", detail)
        text = re.sub(r"\s*\bby [A-Za-z0-9._]+$", "", text)  # shown in the Who column
        actor = r["actor"] or ""
        for name in {actor, names.get(actor, "")} - {""}:
            text = text.replace(f" by {name}", " ").replace(f"by {name}", "")  # shown in the Who column
        if numbered:
            said = CASE_WORDS[r["action"]].format(case=numbered[1], programme=programmes.name(numbered[2]))
            rest = text.strip(" :,")
            text = f"{said}: {rest}" if rest else said
        else:
            text = _readable(r["action"], text.strip(), child, wording)
        for said, meant in _CHANNEL_WORDS.get(r["channel"] or "", ()):
            text = text.replace(said, meant)
        chatbot = "Web app chatbot" if r["channel"] == "app" else "WhatsApp chatbot"
        who = names.get(actor, actor) if actor else ("Family" if r["action"] in FAMILY_EVENTS else chatbot)
        by = "staff" if actor else ("family" if r["action"] in FAMILY_EVENTS else "system")
        if r["action"] == "login_failed" and not actor:
            who, by = "Unknown", "staff"  # a sign-in attempt is a staff-side security event
        out.append(
            {
                "id": r["id"],
                "at": r["at"],
                "action": r["action"],
                **describe(r["action"]),
                "who": who,
                "by": by,
                "family": family_number(r["family"]) if r["family"] else _who_was(r, removed),
                "child": child,
                "case": link or (aid if aid and case_child(aid) else ""),
                "detail": text,
            }
        )
    return out


def _who_was(r, removed: set[str]) -> str:
    """The family of an entry with no family id: by its number, from before the log kept IDs
    only; or a number that belongs to no family (it wrote on WhatsApp but is not registered)."""
    if not r["sender_id"]:
        return NOT_REGISTERED if r["channel"] else ""
    return REMOVED_FAMILY if r["sender_id"] in removed else staff_actions.who(r["channel"], r["sender_id"])


def matching(entries: list[dict], *, tab: str = "", category: str = "", who: str = "", q: str = "") -> list[dict]:
    """The entries a staff member asked for. `tab`: "staff" (staff actions), "other" (families
    and the chatbot) or "" (all); `q` searches the details, family, child, person and event."""
    q = q.strip().lower()
    out = []
    for e in entries:
        if (tab == "staff" and e["by"] != "staff") or (tab == "other" and e["by"] == "staff"):
            continue
        if (category and e["category"] != category) or (who and e["who"] != who):
            continue
        if q and not any(q in (e[k] or "").lower() for k in ("detail", "family", "child", "who", "label")):
            continue
        out.append(e)
    return out


def _plain_text(value: object) -> str:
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
    w.writerow(["When", "Who", "What", "Child", "Family", "Details", "Entry"])
    for e in entries:
        row = (e["at"], e["who"], e["label"], e["child"], e["family"], e["detail"], e["id"])
        w.writerow([_plain_text(v) for v in row])
    return "\ufeff" + buf.getvalue()
