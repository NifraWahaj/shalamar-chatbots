"""Both sides of every exchange with a family, kept for staff (the case page) and the study: what
the family wrote, next to what they were told, as they saw it (src/shalamar/urdu.py)."""

from __future__ import annotations

from typing import Any

from shalamar import urdu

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


def record(store: Any, channel: str, sender_id: str, text: str | None, replies: list, *, pending=None,
           unregistered: bool = False, case: str | None = None) -> None:  # fmt: skip
    """`text` None: nothing came in (a greeting). A number nobody registered: that it wrote is
    kept, not what (it has agreed to nothing). `case`: the case the family is on now, as its
    chatbot says, which the messages are kept under (with any kept before it started)."""
    urdu.for_family(store, sender_id, replies)  # recorded as the family saw it
    log = getattr(store, "log_message", None)
    if log is None:
        return
    if text is not None and unregistered:
        text = NOT_KEPT
    aid = case or None
    if text is not None:
        data = {"pending": pending} if pending else {}
        to_doctor = next((r for r in replies if r.kind == "to_doctor"), None)
        if to_doctor:
            data["to_doctor"] = to_doctor.data.get("by", "")
        log(channel, sender_id, "in", kind="text", text=(text or "").strip(), data=data or None, case_ref=aid)
    for r in replies:
        if r.kind in ("understood", "to_doctor"):
            continue
        log(channel, sender_id, "out", kind=r.kind, text=r.text, data=r.data, case_ref=aid)
    if aid:
        store.attach_messages(channel, sender_id, aid)
