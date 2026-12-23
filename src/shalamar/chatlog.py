"""Both sides of every exchange with a family, kept for staff (the case page) and the study: what
the family wrote, next to what they were told, as they saw it (src/shalamar/urdu.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from shalamar import media, urdu

NOT_KEPT = "(message not kept: this number is not registered)"
# Before a number has agreed to a chatbot's consent, what it types is not kept: only that it wrote,
# and the sign-up choices themselves (its language, its answer to the consent). A code is kept as
# whether it was right, never the code.
BEFORE_CONSENT = "(message not kept: before consent)"
CODE_ACCEPTED = "(sent a code: accepted)"
CODE_NOT_ACCEPTED = "(sent a code: not accepted)"
# How each kind the chatbot cannot open shows in the conversation staff see.
UNREAD = {
    "audio": "sent a voice note",
    "image": "sent a photo",
    "video": "sent a video",
    "document": "sent a document",
    "sticker": "sent a sticker",
    "location": "sent a location",
    "contacts": "sent a contact",
}


def unread(message: dict) -> str:
    """What a message the chatbot cannot open shows as: "sent a voice note"."""
    return UNREAD.get(message.get("type", ""), "sent a message the chatbot cannot read")


def keep(store: Any, channel: str, sender_id: str, said: Any, *, programme: str | None,
         require_enrolment: bool = True) -> None:  # fmt: skip
    """One exchange (plug.Exchange) in the conversation log, by the platform's rules: a number nobody
    registered, or switched off, keeps only that it wrote; before it agrees to `programme`'s consent (any of its
    programmes', for None) what it typed is not kept."""
    text = said.text
    if text is not None and require_enrolment:
        text = may_keep(store, sender_id, text, typed=said.typed, programme=programme)
    record(store, channel, sender_id, text, list(said.replies), programme=programme or "", case=said.case,
           fields=said.fields, sent_fields=said.sent_fields, as_seen=said.as_seen, attach=said.attach)  # fmt: skip


def may_keep(store: Any, sender_id: str, text: str, *, typed: bool, programme: str | None) -> str:
    """What may be kept of a message from this number: its words, or only that it wrote."""
    from shalamar import access as acc

    if acc.state_of(store.enrolment(sender_id)) in (acc.UNKNOWN, acc.DISABLED):
        return NOT_KEPT  # switched off too: only that it wrote (Nifra, 23 Dec 2026)
    return BEFORE_CONSENT if typed and not _agreed(store, sender_id, programme) else text


def _agreed(store: Any, number: str, programme: str | None) -> bool:
    mine = [programme] if programme else sorted(store.programmes(number))
    return any(store.consent(number, p) == "agreed" for p in mine)


def record(store: Any, channel: str, sender_id: str, text: str | None, replies: list, *, programme: str,
           pending=None, unregistered: bool = False, case: str | None = None, fields: Any = None, sent_fields: Any = None,
           as_seen: bool = True, attach: bool = True) -> None:  # fmt: skip
    """`text` None: nothing came in (a greeting). A number nobody registered: that it wrote is
    kept, not what (it has agreed to nothing). `case`: the case the family is on now, as its
    chatbot says, which the messages are kept under (with any kept before it started). `programme`:
    the chatbot they were for, "" for the platform's own."""
    if as_seen:
        urdu.for_family(store, sender_id, [r for r in replies if hasattr(r, "data")])  # as the family saw it
    log = getattr(store, "log_message", None)
    if log is None:
        return
    if text is not None and unregistered:
        text = NOT_KEPT
    aid = case or None
    if text is not None:
        data = dict(fields or {})
        if pending:
            data["pending"] = pending
        to_doctor = next((r for r in replies if r.kind == "to_doctor"), None)
        if to_doctor:
            data["to_doctor"] = to_doctor.data.get("by", "")
        log(channel, sender_id, "in", kind="text", text=(text or "").strip(), data=data or None, case_ref=aid,
            programme=programme)  # fmt: skip
    for r in replies:
        if r.kind in ("understood", "to_doctor"):
            continue
        data = _data(r)
        if sent_fields:
            data = {**data, **sent_fields}
        log(channel, sender_id, "out", kind=r.kind, text=r.text, data=data, case_ref=aid, programme=programme)
    if aid and attach:
        store.attach_messages(channel, sender_id, aid, programme)


def _data(sent: Any) -> dict:
    """What is kept with one thing sent, for staff to see it as the family did: a Reply's data; an
    item's choices, its picture or clip, its map pin, and which question it asks."""
    if hasattr(sent, "data"):
        return sent.data
    kept: dict = {}
    if options := list(getattr(sent, "options", ()) or ()):
        kept["options"] = options
    if sent.kind in ("image", "video") and isinstance(file := getattr(sent, "file", None), Path):
        kept["image"] = media.name_of(file)
    if place := getattr(sent, "place", None):
        kept["place"] = str(dict(place).get("name") or "")
    if question := getattr(sent, "question", ""):
        kept["question"] = str(question)
    return kept
