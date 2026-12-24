"""
Hospital announcements: a notice Shalamar staff send to families from the
staff pages, such as a vaccination campaign, a new service or clinic, a hospital notice or health
advice. It goes to every registered family, to one family, or to one child's family: a subject one
of the chatbots names (its `notice_subjects`: the paediatric chatbot's children), given here as
`subjects` (each `{"id", "name", "mr", "household", "registered"}`).

A notice goes out the way staff messages do (the outbox), on the channel the family last wrote
on, and is kept in their conversation as from Shalamar, not the chatbot. Some families cannot be
reached, and each is recorded with the reason:

  - WhatsApp lets a business send a free message only within 24 hours of the family's last
    message; after that it needs a Meta-approved template, which there is not yet;
  - a family that has not sent their code, or never written, has no conversation to send to;
  - a family whose chatbot staff stopped, or whose number is switched off, is skipped.

Nothing is sent while the chatbot is paused for every family.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from shalamar import access as acc

KINDS = {
    "vaccination": "Vaccination campaign",
    "service": "New service or clinic",
    "notice": "Hospital notice",
    "advice": "Health advice",
}
AUDIENCES = ("all", "family", "child")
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
}


def _parse(stamp: str) -> datetime:
    moment = datetime.fromisoformat(stamp)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _phones(
    store: Any, audience: str, family: str, child_id: str, subjects: Sequence[dict] = ()
) -> tuple[list[str], str, str | None]:
    """The numbers a notice is for, a label for the history, and the child it is about."""
    if audience == "all":
        return [e["phone"] for e in store.enrolments()], "All registered families", None
    if audience == "family":
        e = store.enrolment(family)
        if e is None:
            raise ValueError("This number is not registered.")
        return [e["phone"]], f"One family (...{e['phone'][-4:]})", None
    kid = next((s for s in subjects if s["id"] == child_id), None) if child_id else None
    if kid is None:
        raise ValueError("Choose the patient.")
    phones = [p["phone"] for p in store.family_phones(kid["household"])]
    if not phones:
        raise ValueError("This patient's family has no registered number.")
    return phones, f"About {kid['name']} ({kid['mr'] or 'no MR'})", kid["name"]


def _route(store: Any, phone: str, now: datetime) -> tuple[str, str]:
    """(channel, status) for one number."""
    e = store.enrolment(phone)
    if not e or not e.get("enabled"):
        return "", "switched_off"
    if acc.state_of(e) != acc.ACTIVE:
        return "", "not_signed_in"
    home, theirs = store.household_for("phone", phone), store.programmes(phone)
    if theirs and all(store.held(home, p) for p in theirs):  # every chatbot of theirs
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
        return f"Keep the heading to {MAX_HEADING} characters."
    if audience not in AUDIENCES:
        return "Choose who it is for."
    if not text.strip():
        return "Write the message."
    if len(text) > MAX_TEXT:
        return f"Keep the message to {MAX_TEXT} characters."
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


def preview(store: Any, audience: str, family: str = "", child_id: str = "", subjects: Sequence[dict] = ()) -> dict:
    """Who a notice would reach now, before it is sent."""
    try:
        phones, label, _ = _phones(store, audience, family, child_id, subjects)
    except ValueError as exc:
        return {"error": str(exc)}
    now = datetime.now(UTC)
    routes = [(p, *_route(store, p, now)) for p in phones]
    return {"ok": True, "audience_label": label, **_counts(routes)}


def message(kind: str, text: str, child: str | None) -> str:
    """What the family receives: clearly from the hospital, not the chatbot."""
    head = f"Shalamar Hospital notice about {child}" if child else "Shalamar Hospital notice"
    heading = KINDS.get(kind, kind).strip()
    return f"{head} ({heading}):\n{text.strip()}" if heading else f"{head}:\n{text.strip()}"


def send(
    store: Any,
    by: dict,
    kind: str,
    text: str,
    audience: str,
    family: str = "",
    child_id: str = "",
    subjects: Sequence[dict] = (),
) -> dict:
    """Send a notice now; every family it was meant for is recorded, reached or not."""
    problem = _check(kind, text, audience)
    if problem:
        return {"error": problem}
    if store.paused():
        return {"error": "The chatbot is paused for every family. Nothing can be sent until it is back on."}
    try:
        phones, label, child = _phones(store, audience, family, child_id, subjects)
    except ValueError as exc:
        return {"error": str(exc)}
    now = datetime.now(UTC)
    body = message(kind, text, child)
    # To one family or about one child: what was sent, and to whom, are about that family, so they
    # are kept in its history (deleted with it), and the notice holds only where (IDs only).
    home = store.family_of("phone", phones[0]) if audience != "all" and phones else ""
    if home:
        kept_text = store.keep_words(home, "announcement_sent", text.strip())
        kept_label = store.keep_words(home, "announcement_sent", label)
    else:
        kept_text, kept_label = text.strip(), label
    aid = store.add_announcement(kind, kept_text, audience, kept_label, by["name"])
    routes = []
    for phone in phones:
        channel, status = _route(store, phone, now)
        if status == SENT:
            store.queue_out(channel, phone, body)
            store.log_message(
                channel, phone, "out", kind="staff", text=body, data={"by": by["name"], "announcement": aid}
            )
        store.add_announcement_delivery(aid, phone, channel, status)
        routes.append((phone, channel, status))
    out = _counts(routes)
    # To one family or about one child, the label says who (a child's name, an MR number): it goes
    # in that family's history, not the Audit Log.
    one = (phones[0] if phones else "") if audience != "all" else ""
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


def history(store: Any) -> list[dict]:
    """The notices sent, newest first. A notice to one family shows its words from that family's
    history; once the family is removed, that it went to a removed family."""
    rows = store.announcements()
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
        for r in store.announcements()
    ]


REMOVED_FAMILY = "Removed family"
REMOVED_WORDS = "(removed with the family)"


def recipients(store: Any, subjects: Sequence[dict] = ()) -> dict:
    """The families and children staff can choose from (no clinical detail)."""
    families: list[dict] = []
    children: list[dict] = []
    for e in store.enrolments():
        home = store.household_for("phone", e["phone"])
        kids = [s for s in subjects if s["household"] == home and s["registered"]]
        families.append(
            {
                "phone": e["phone"],
                "label": ", ".join(k["name"] for k in kids) or "No children",
            }
        )
        children.extend({"id": k["id"], "name": k["name"], "mr": k["mr"], "phone": e["phone"]} for k in kids)
    return {"families": families, "children": children}
