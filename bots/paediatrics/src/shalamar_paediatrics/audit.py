"""The paediatric chatbot's own entries in the Audit Log (src/shalamar/audit_log.py): their names and
filters, which a family's own messages cause, and their details in plain words; and the children and
checks the log names by id, for the page to show by name (its `audit_words`, `audit_names` and
`audit_details` hooks)."""

from __future__ import annotations

import re
from typing import Any

from shalamar.audit_log import Words, tidy

# Each event: its plain name, the filter it belongs to (audit_log.CATEGORIES), and how it is marked
# ("warn" amber, "bad" red, or none). Some are no longer written but are kept for older entries.
EVENTS: dict[str, tuple] = {
    "doctor_findings": ("Clinician triage and findings recorded", "staff"),
    "medicine_started": ("Medicine follow-up started", "staff"),
    "medicine_stopped": ("Medicine follow-up stopped by a doctor", "staff"),
    "medicine_stopped_by_family": ("Family stopped the medicine reminders", "assess"),
    "medicine_answer": ("Family answered a medicine reminder", "assess"),
    "medicine_reaction": ("Reaction to a medicine reported", "problems", "bad"),
    "cannot_attend": ("Family said they cannot come", "assess"),
    "profile": ("Child profile given by the family", "assess"),
    "profile_started": ("Family opened the child profile", "assess"),
    "child_not_on_record": ("Child not on record: told to come in", "families"),
    "registered_child": ("Child added", "families"),
    "started_assessment": ("Assessment started", "assess"),
    "completed_assessment": ("Assessment finished", "assess"),
    "immunisation": ("Vaccine question answered", "assess"),
    "outcome_changed": ("Outcome changed after a correction", "assess", "warn"),
    "switched_child": ("Switched to another child mid-check", "assess"),
    "reading_failed": ("Reading a message timed out", "problems", "warn"),
    "checkin_sent": ("Check-in sent", "assess"),
    "checkin_answered": ("Check-in answered", "assess"),
    "checkin_staff_call": ("Check-in could not be sent: phone the family", "problems", "warn"),
    "checkin_unanswered": ("Check-in not answered", "problems", "warn"),
    "checkin_brought_forward": ("Check-in sent early", "staff"),
    "rechecked_mention": ("Parent asked again: mentioned a symptom, then said no", "assess"),
    "answer_changed": ("Answer changed after a later message", "assess", "warn"),
    "child_edited": ("Child details corrected", "families"),
    "child_code_issued": ("New code issued for a child", "families"),
    "child_code_accepted": ("Family sent a child's code", "families"),
    "locked_child_named": ("Named a child whose code is still to be sent", "families"),
    "child_mr_added": ("MR number added to a child", "families"),
    "child_mr_removed": ("MR number removed from a child", "families"),
    "child_linked": ("Child marked as the same child as another record", "families", "warn"),
    "child_unlinked": ("Same-child link removed", "families"),
    "enrolled": ("Family registered", "families"),
    "parent_agreed_at_registration": ("Parent agreed at registration", "families"),
    "off_topic": ("First message not about the child: asked again", "assess"),
    "duplicate_overridden": ("Possible duplicate child registered anyway", "families", "warn"),
    "picture_shown": ("Family asked to see a picture", "assess"),
    "profile_reminder": ("Profile reminder sent (about 23 hours later)", "assess"),
    "not_measured": ("Temperature could not be measured", "assess"),
    "picture_after_unsure": ('Picture shown after "not sure"', "assess"),
    "emergency_bypass": ("Emergency answered for an unregistered number", "problems", "bad"),
    "injury_emergency": ("Injury in the first message: sent to emergency", "assess", "bad"),
    "answer_undone": ("Parent went back to change an answer", "assess"),
    "restarted": ("Parent started again", "assess"),
    "resume_offered": ("Offered to carry on an unfinished assessment", "assess"),
    "resumed": ("Parent carried on", "assess"),
    "resume_declined": ("Parent chose to start again", "assess"),
    "out_of_scope_adult": ("Adult asking about themselves", "assess", "warn"),
    "study_exported": ("Case data exported (de-identified)", "accounts"),
    "app_signin_locked": ("Web app sign-in locked after wrong codes", "families", "bad"),
    "app_signed_out": ("Family signed out of the web app", "families"),
    "app_notifications_on": ("Family turned on the web app's notifications", "families"),
    "app_notifications_off": ("Family turned off the web app's notifications", "families"),
}
# Its events a family's own messages cause (as opposed to staff, or the chatbot itself).
FAMILY_EVENTS = frozenset(
    {
        "switched_child",
        "started_assessment",
        "immunisation",
        "cannot_attend",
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
        "app_signed_out",
        "app_notifications_on",
        "app_notifications_off",
    }
)
WORDS = Words(events=EVENTS, family_events=FAMILY_EVENTS)

OUTCOME = {"pink": "Emergency now", "yellow": "Seen at Shalamar OPD today", "green": "Care at home"}
CHECKIN_RESULT = {"green": "getting better", "yellow": "should be seen today", "pink": "emergency"}
STAGE_NAMES = {
    "identify": "while choosing the child",
    "opening": "before describing the problem",
    "asking": "during the questions",
    "naming": "while adding a child",
    "consent": "at the consent step",
}
# What an entry means, for its entries whose own detail says nothing more.
DETAILS = {
    "started_assessment": "new check started on WhatsApp",
    "checkin_sent": "check-in questions sent on WhatsApp",
    "checkin_staff_call": "over 24 hours since the family last wrote: phone them",
    "checkin_unanswered": "no reply within 24 hours: phone the family",
    "checkin_brought_forward": "check-in sent now instead of on its due day",
    "emergency_bypass": "emergency words on WhatsApp: told to call 1122 or go to Shalamar emergency now",
    "injury_emergency": "an injury, burn, bite, poisoning or swallowed object: told to go to Shalamar emergency now",
    "cannot_attend": "family unable to attend Shalamar: given the interim care steps",
    "off_topic": "first message did not describe the child's illness: asked once more",
    "resume_offered": "earlier check left unfinished: asked to carry on or start again",
    "resumed": "carried on with the earlier check",
    "resume_declined": "chose to start a new check",
    "profile_started": "began the child's profile for the doctor",
    "profile": "child's profile saved for the doctor",
    "doctor_findings": "recorded the clinician triage and findings for {child}'s check",
    "registered_child": "{child} added to the family's record",
    "immunisation": "vaccine question answered",
    "picture_shown": "picture sent on WhatsApp",
    "picture_after_unsure": "picture sent after \u201cnot sure\u201d",
    "not_measured": "temperature could not be measured",
    "app_signin_locked": "5 wrong codes: this number's web app sign-in locked for 15 minutes",
    "app_signed_out": "signed out of the web app",
    "app_notifications_on": "notifications allowed on a phone or computer",
    "app_notifications_off": "notifications turned off on a phone or computer",
}


def details(signs: dict[str, str], items: list[tuple[str, str, str]]) -> list[str]:
    """Each (action, text, child) of its entries in plain words: no internal ids, no repeats of the
    other columns, never empty where it has something to say. `signs`: each question's name."""
    out = []
    for action, text, child in items:
        said = _plain(action, text, child, signs)
        if not said and action in DETAILS:
            said = DETAILS[action].format(child=child or "the child")
        out.append(said[:1].upper() + said[1:] if said else said)
    return out


def _plain(action: str, text: str, child: str, signs: dict[str, str]) -> str:
    if action == "completed_assessment":
        return OUTCOME.get(text, text)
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
            return f"typed \u201cgo back\u201d to change: {signs.get(m.group(1), m.group(1).replace('_', ' '))} (was {was})"
    if action == "outcome_changed":
        m = re.match(r"(\w+)->(\w+)", text)
        if m:
            return f"result changed after a correction: {OUTCOME.get(m.group(1), m.group(1))} to {OUTCOME.get(m.group(2), m.group(2))}"
    if action == "rechecked_mention":
        m = re.match(r"(\w+) '(.*)'", text)
        if m:
            return f"asked again about {signs.get(m.group(1), m.group(1).replace('_', ' '))} (the parent wrote \u201c{m.group(2)}\u201d)"
    if action == "immunisation":
        return {"True": "vaccines up to date", "False": "vaccines behind", "None": "not sure"}.get(text, text)
    if action in ("picture_shown", "picture_after_unsure", "not_measured"):
        return signs.get(text, text.replace("_", " "))
    return tidy(text, child)


def names(store: Any, subjects: list[str], refs: list[str]) -> dict:
    """The children of these ids (name, date of birth, MR number) and the child of each of these
    checks, for those still on record."""
    kids: dict[str, dict] = {}
    for cid in dict.fromkeys(subjects):
        k = store.get_child(cid) if cid else None
        if k is not None:
            kids[cid] = {"name": k.label, "dob": k.dob or "", "mr": k.emr_id or k.id}
    checks: dict[str, str] = {}
    for ref in dict.fromkeys(refs):
        row = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (ref,)).fetchone()
        if row is not None:
            checks[ref] = row["child_id"]
            if row["child_id"] and row["child_id"] not in kids and (k := store.get_child(row["child_id"])):
                kids[row["child_id"]] = {"name": k.label, "dob": k.dob or "", "mr": k.emr_id or k.id}
    return {"subjects": kids, "cases": checks}
