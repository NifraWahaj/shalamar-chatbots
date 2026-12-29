"""
Hospital announcements: a notice Shalamar staff send to families from the
staff pages, such as a vaccination campaign, a new service or clinic, a hospital notice or health
advice. It goes to every registered family, to the families of one chatbot, to one family, or to one
patient's family: a subject one of the chatbots names (its `notice_subjects`), given here as
`subjects` (each `{"id", "name", "mr", "household", "registered"}`).

Staff send only to the chatbots they work in (`Sender`); every family at once needs all of them. A
family that uses several chatbots gets a notice once.

A notice goes out the way staff messages do (the outbox), on the channel the family last wrote
on, and is kept in their conversation as from Shalamar, not the chatbot. Some families cannot be
reached, and each is recorded with the reason:

  - WhatsApp lets a business send a free message only within 24 hours of the family's last
    message; after that it needs a Meta-approved template, which there is not yet;
  - a family that has not sent their code, or never written, has no conversation to send to;
  - a family whose chatbot staff stopped, or whose number is switched off, is skipped;
  - a notice to one chatbot's families also skips those not taking part in its study.

Nothing is sent while the chatbot it is for, or every chatbot, is paused.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from shalamar import access as acc
from shalamar import lines, programmes
from shalamar.paths import ROOT

# The words are the platform's lines (languages/lines.yaml): a family gets them in its own language
# as the notice leaves (src/shalamar/translation.py). What staff write under them is sent as written.
_say = lines.lookup(ROOT / "languages")
KINDS = {
    "vaccination": _say("notice.kind.vaccination"),
    "service": _say("notice.kind.service"),
    "notice": _say("notice.kind.notice"),
    "advice": _say("notice.kind.advice"),
}
AUDIENCES = ("all", "programme", "family", "child")
ONE_FAMILY = ("family", "child")
MAX_TEXT = 600
MAX_HEADING = 40  # any heading staff choose ("Vaccination campaign"); the old fixed types still read as before
WINDOW = timedelta(hours=24)

SENT = "sent"
REASONS = {
    SENT: "Sent",
    "window": "Not sent: last wrote over 24 hours ago (needs the WhatsApp Business number)",
    "not_signed_in": "Not sent: code not sent yet",
    "no_chat": "Not sent: never used the chatbot",
    "stopped": "Not sent: chatbot stopped for this family",
    "switched_off": "Not sent: access switched off",
    "not_taking_part": "Not sent: not taking part in this chatbot's study",
}
NOT_YOURS = "Choose a chatbot you work in."
NOT_EVERY = "Only staff who work in every chatbot can send to all families."


@dataclass(frozen=True)
class Sender:
    """Whose families a staff member may write to: those of the chatbots they work in."""

    works_in: frozenset[str]

    @property
    def every(self) -> bool:
        return self.works_in >= set(programmes.known())

    def reaches(self, store: Any, phone: str) -> bool:
        return self.every or bool(store.programmes(phone) & self.works_in)


def sender(user: dict) -> Sender:
    return Sender(frozenset(programmes.of_staff(user)))


def _parse(stamp: str) -> datetime:
    moment = datetime.fromisoformat(stamp)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _phones(
    store: Any, who: Sender, audience: str, family: str, child_id: str, subjects: Sequence[dict], programme: str
) -> tuple[list[str], str, str | None]:
    """The numbers a notice is for, a label for the history, and the patient it is about. Refuses
    (ValueError) anyone `who` may not write to, in the words used for one that does not exist."""
    if audience == "all":
        if not who.every:
            raise ValueError(NOT_EVERY)
        return [e["phone"] for e in store.enrolments()], "All registered families", None
    if audience == "programme":
        if programme not in who.works_in or programme not in programmes.known():
            raise ValueError(NOT_YOURS)
        phones = [e["phone"] for e in store.enrolments() if programme in store.programmes(e["phone"])]
        return phones, f"Families of {programmes.name(programme)}", None
    if audience == "family":
        e = store.enrolment(family)
        if e is None or not who.reaches(store, e["phone"]):
            raise ValueError("This number is not registered.")
        return [e["phone"]], f"One family (...{e['phone'][-4:]})", None
    kid = next((s for s in subjects if s["id"] == child_id), None) if child_id else None
    if kid is None:
        raise ValueError("Choose the patient.")
    phones = [p["phone"] for p in store.family_phones(kid["household"]) if who.reaches(store, p["phone"])]
    if not phones:
        raise ValueError("This patient's family has no registered number.")
    return phones, f"About {kid['name']} ({kid['mr'] or 'no MR'})", kid["name"]


def _route(store: Any, phone: str, now: datetime, programme: str = "") -> tuple[str, str]:
    """(channel, status) for one number; for a notice to one chatbot's families, as they stand with
    that chatbot."""
    e = store.enrolment(phone)
    if not e or not e.get("enabled"):
        return "", "switched_off"
    if acc.state_of(e) != acc.ACTIVE or (programme and not store.programme_unlocked(phone, programme)):
        return "", "not_signed_in"
    if programme and store.consent(phone, programme) in ("declined", "withdrawn"):
        return "", "not_taking_part"
    home = store.household_for("phone", phone)
    theirs = {programme} if programme else store.programmes(phone)
    if theirs and all(store.held(home, p) for p in theirs):  # every one it could come from
        return "", "stopped"
    last = store.last_channel(phone)
    if last is None:
        return "", "no_chat"
    channel, at = last
    if channel == "whatsapp" and now - _parse(at) > WINDOW:
        return channel, "window"
    return channel, SENT


def _check(kind: str, text: str, audience: str) -> str | None:
    if len(kind) > MAX_HEADING:
        return f"Use at most {MAX_HEADING} characters for the heading."
    if audience not in AUDIENCES:
        return "Choose the recipients."
    if not text.strip():
        return "Enter a message."
    if len(text) > MAX_TEXT:
        return f"Use at most {MAX_TEXT} characters for the message."
    return None


def _counts(routes: list[tuple[str, str, str]]) -> dict:
    counts: dict[str, int] = {}
    for _, _, status in routes:
        counts[status] = counts.get(status, 0) + 1
    return {
        "total": len(routes),
        "sent": counts.get(SENT, 0),
        "breakdown": [{"status": s, "text": REASONS[s], "count": n} for s, n in counts.items()],
    }


def preview(
    store: Any,
    who: Sender,
    audience: str,
    family: str = "",
    child_id: str = "",
    subjects: Sequence[dict] = (),
    programme: str = "",
) -> dict:
    """Who a notice would reach now, before it is sent."""
    try:
        phones, label, _ = _phones(store, who, audience, family, child_id, subjects, programme)
    except ValueError as exc:
        return {"error": str(exc)}
    now = datetime.now(UTC)
    only = programme if audience == "programme" else ""
    routes = [(p, *_route(store, p, now, only)) for p in phones]
    return {"ok": True, "audience_label": label, **_counts(routes)}


def message(kind: str, text: str, child: str | None) -> str:
    """What the family receives: clearly from the hospital, not the chatbot."""
    heading = KINDS.get(kind, kind).strip()
    if child and heading:
        head = _say("notice.head_about_kind").format(child=child, kind=heading)
    elif child:
        head = _say("notice.head_about").format(child=child)
    elif heading:
        head = _say("notice.head_kind").format(kind=heading)
    else:
        head = _say("notice.head")
    return f"{head}\n{text.strip()}"


def send(
    store: Any,
    who: Sender,
    by: dict,
    kind: str,
    text: str,
    audience: str,
    family: str = "",
    child_id: str = "",
    subjects: Sequence[dict] = (),
    programme: str = "",
) -> dict:
    """Send a notice now; every family it was meant for is recorded, reached or not."""
    problem = _check(kind, text, audience)
    if problem:
        return {"error": problem}
    try:
        phones, label, child = _phones(store, who, audience, family, child_id, subjects, programme)
    except ValueError as exc:
        return {"error": str(exc)}
    only = programme if audience == "programme" else ""
    if all(store.paused(p) for p in ([only] if only else programmes.known() or [""])):  # each alone, or all
        which = f"The {programmes.name(only)} chatbot" if only else "The chatbot"
        return {"error": f"{which} is paused for every family. Nothing can be sent until it is back on."}
    one_family = audience in ONE_FAMILY
    now = datetime.now(UTC)
    body = message(kind, text, child)
    # To one family or about one patient: what was sent, and to whom, are about that family, so they
    # are kept in its history (deleted with it), and the notice holds only where (IDs only).
    home = store.family_of("phone", phones[0]) if one_family and phones else ""
    if home:
        kept_text = store.keep_words(home, "announcement_sent", text.strip())
        kept_label = store.keep_words(home, "announcement_sent", label)
    else:
        kept_text, kept_label = text.strip(), label
    aid = store.add_announcement(kind, kept_text, f"programme:{only}" if only else audience, kept_label, by["name"])
    routes = []
    for phone in phones:
        channel, status = _route(store, phone, now, only)
        if status == SENT:
            store.queue_out(channel, phone, body)
            store.log_message(
                channel, phone, "out", kind="staff", text=body, data={"by": by["name"], "announcement": aid}
            )
        store.add_announcement_delivery(aid, phone, channel, status)
        routes.append((phone, channel, status))
    out = _counts(routes)
    # To one family or about one patient, the label says who (a name, an MR number): it goes
    # in that family's history, not the Audit Log.
    one = (phones[0] if phones else "") if one_family else ""
    store.audit(
        "announcement_sent",
        sender_id=one,
        detail=f"{KINDS.get(kind, kind) or 'Notice'} to {{words}}: {out['sent']} of {out['total']} sent by {by['username']}"
        if one
        else f"{KINDS.get(kind, kind) or 'Notice'} to {label}: {out['sent']} of {out['total']} sent by {by['username']}",
        words=label if one else "",
        actor=by["username"],
    )
    return {"ok": True, "id": aid, "audience_label": label, **out}


def history(store: Any, who: Sender) -> list[dict]:
    """The notices sent, newest first: those to every family, to the chatbots `who` works in and to
    their families. A notice to one family shows its words from that family's
    history; once the family is removed, that it went to a removed family."""
    rows = store.announcements()
    if not who.every:
        reached = {
            r["id"]
            for r in rows
            if r["audience"] in ONE_FAMILY
            and any(who.reaches(store, phone) for phone in store.announcement_phones(r["id"]))
        }
        mine = {"all", *(f"programme:{p}" for p in who.works_in)}
        rows = [r for r in rows if r["audience"] in mine or r["id"] in reached]
    refs = [int(v.split(":", 1)[1]) for r in rows for v in (r["text"], r["audience_label"]) if v.startswith("history:")]
    kept = store.history_words(refs)

    def shown(value: str, gone: str) -> str:
        return kept.get(int(value.split(":", 1)[1]), gone) if value.startswith("history:") else value

    return [
        {
            "id": r["id"],
            "kind": r["kind"],
            "kind_text": KINDS.get(r["kind"], r["kind"]) or "Hospital notice",
            "text": shown(r["text"], REMOVED_WORDS),
            "audience_label": shown(r["audience_label"], REMOVED_FAMILY),
            "sent_by": r["sent_by"],
            "sent_at": r["sent_at"],
            "sent": int(r["sent"] or 0),
            "not_sent": int(r["not_sent"] or 0),
        }
        for r in rows
    ]


REMOVED_FAMILY = "Removed family"
REMOVED_WORDS = "(removed with the family)"


def choices(who: Sender) -> dict:
    """Whom `who` can choose on the page: every family or not, and the families of which chatbots."""
    return {
        "all_families": who.every,
        "programmes": [{"id": p, "name": programmes.name(p)} for p in programmes.known() if p in who.works_in],
    }
