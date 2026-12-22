"""
WhatsApp adapter: Meta Cloud API <-> the conversation engine.

    uv run python -m shalamar.whatsapp          # listens on 127.0.0.1:8001

`create_app(conv)` builds the webhook for one conversation (and its database), as
`shalamar.web.create_app` does for the staff pages: nothing is opened when this module is
imported, so tests and tools build their own.

This is the second adapter, and it exists to be thin. It receives Meta's
webhooks, pulls (phone number, text) out of them, calls the same
conv.handle() the web UI calls, and posts the replies back. It contains no
clinical logic and no conversation logic - if it did, the refactor that
separated those out would have been pointless.

WHAT LEAVES THE MACHINE
-----------------------
Everything in the conversation. WhatsApp is Meta's closed network, so the
caregiver's phone number, what they type about the child, and every
question and answer transit Meta's servers. The stored record does not -
that stays in the local database - but the conversation itself is not
private to Shalamar. Shalamar accepted this in choosing WhatsApp for the
pilot.

CREDENTIALS
-----------
Read from the environment, never from the repository:

    WHATSAPP_TOKEN            access token        (Meta app -> WhatsApp -> API Setup)
    WHATSAPP_PHONE_NUMBER_ID  sender id           (same page)
    WHATSAPP_VERIFY_TOKEN     any string you pick (must match the webhook config)
    WHATSAPP_APP_SECRET       app secret          (App Settings -> Basic)

With none of them set the adapter still runs: it prints what it would have
sent instead of sending, so the whole loop is testable before any Meta
account exists.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, BackgroundTasks, FastAPI, Request
from fastapi.responses import PlainTextResponse

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split
from shalamar import access as acc
from shalamar import health, logs, settings, urdu
from shalamar.conversation import Conversation, state_token
from shalamar.engine import Engine
from shalamar.logs import masked
from shalamar.media import media_path
from shalamar.paths import ROOT
from shalamar.programmes import PAEDIATRICS
from shalamar.store import SQLiteStore

if TYPE_CHECKING:
    from shalamar.router import Router

log = logging.getLogger("shalamar.whatsapp")  # not __name__: run as -m it is "__main__"

HOST, PORT = settings.get().bind_host, settings.get().bot_port
CHANNEL = "whatsapp"
# Meta supports each version for about two years (v27.0: November 2026). The same version is in
# health.py and tools/whatsapp_doctor.py: change all three together, then run a phone test.
GRAPH_VERSION = "v27.0"

TOKEN = settings.get().whatsapp_token.get_secret_value()
PHONE_NUMBER_ID = settings.get().whatsapp_phone_number_id
VERIFY_TOKEN = settings.get().whatsapp_verify_token.get_secret_value()
APP_SECRET = settings.get().whatsapp_app_secret.get_secret_value()

# Print the actual conversation to the terminal. Off by default: this is
# patient content, and a health system should not scatter it through logs
# as a matter of course. Useful for debugging.
VERBOSE = settings.get().whatsapp_verbose

LIVE = bool(TOKEN and PHONE_NUMBER_ID)

REQUIRE_ENROLMENT = settings.get().require_enrolment


def make_conversation(db: Path | None = None) -> Conversation:
    """The conversation the webhook answers with, on the database at `db` (TRIAGE_DB by default)."""
    return Conversation(Engine(), SQLiteStore(db) if db else SQLiteStore(), REQUIRE_ENROLMENT)


# ----------------------------------------------------------------------
# Incoming
# ----------------------------------------------------------------------


def signature_ok(raw: bytes, header: str | None) -> bool:
    """Meta signs every webhook. Without this check the endpoint accepts a
    forged conversation from anyone who finds the URL, which for a health
    system is not acceptable. Skipped only when no secret is configured,
    i.e. local testing."""
    if not APP_SECRET:
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def messages_in(payload: dict) -> list[dict]:
    """Pull user messages out of Meta's envelope.

    The same webhook also delivers delivery receipts and read receipts.
    Those carry no message, and treating them as one would restart a
    conversation every time a tick turned blue.
    """
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                out.append(message)
    return out


# What a state token looks like: conversation.state_token gives eight hexadecimal characters.
# Matched strictly, so an option whose own id happens to hold a full stop is never mistaken for
# a tokenised one and cut in half.
_TOKEN = re.compile(r"^[0-9a-f]{8}$")


def _split_tap(raw: str) -> tuple[str | None, str]:
    """ "<token>.<answer>" -> (token, answer); anything else -> (None, the id as sent)."""
    token, sep, answer = raw.partition(".")
    if sep and _TOKEN.match(token):
        return token, answer
    return None, raw


def tap_token(message: dict) -> str | None:
    """The state this button was sent for, or None if it carries none.

    Every button we send is named "<token>.<answer>" (see `as_messages`). A tap whose token no
    longer matches the family's state is an answer to a question that is already finished, and
    is not taken. None means a button from before tokens were added: those are still
    accepted, because the alternative is refusing a parent mid-check over our own change.
    """
    if message.get("type") != "interactive":
        return None
    block = message.get("interactive", {})
    reply = block.get("button_reply") or block.get("list_reply") or {}
    return _split_tap(reply.get("id") or "")[0]


def text_of(message: dict) -> str | None:
    """The words a parent sent, whichever way they sent them."""
    kind = message.get("type")
    if kind == "text":
        return message.get("text", {}).get("body", "")
    if kind == "interactive":
        block = message.get("interactive", {})
        reply = block.get("button_reply") or block.get("list_reply") or {}
        # Option ids are the 1-based position, matching what the web UI
        # sends, so the conversation layer needs no special case. The state
        # token in front of it is ours, not the parent's answer.
        token, answer = _split_tap(reply.get("id") or "")
        if token:
            return answer
        return answer or reply.get("title")
    if kind == "button":
        return message.get("button", {}).get("text", "")
    return None


UNSUPPORTED_ASK = (
    "I can only read written messages at the moment - I cannot open photos, "
    "voice notes or documents. Please type what is worrying you about your child."
)
# Said under it the first time only in a check (Conversation.unreadable).
UNSUPPORTED_URGENT = "If your child is very unwell, take them to Shalamar emergency now or call 1122."
UNSUPPORTED = f"{UNSUPPORTED_ASK}\n\n{UNSUPPORTED_URGENT}"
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
# Not messages from the parent: an emoji on one of the chatbot's messages, the chat being
# opened for the first time, a number change. Answering them would be noise.
IGNORED = {"reaction", "request_welcome", "system"}


# ----------------------------------------------------------------------
# Outgoing
# ----------------------------------------------------------------------

MEDIA_DIR = ROOT / "media"
_MEDIA_IDS: dict[str, str] = {}
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    # A short IMNCI clip. WhatsApp takes H.264 video with AAC sound, up
    # to 16 MB; the clips in media/ are made so.
    ".mp4": "video/mp4",
    # A question read aloud, for a parent who cannot read (media/README.md). WhatsApp
    # shows OGG/Opus as a voice note, with a waveform; any other sound file arrives as an
    # attachment. The voice notes in media/audio/ are made so.
    ".ogg": "audio/ogg",
}
# Which kind of WhatsApp message carries each aid.
_AID_KIND = {".mp4": "video", ".ogg": "audio"}


def media_id(name: str) -> str | None:
    """Meta's id for one visual aid, uploading it the first time.

    Meta will not send an image by local path, and a link would have to be
    publicly reachable - which would put clinical illustrations on an open
    URL for anyone to hotlink. Uploading instead keeps them inside the
    WhatsApp account. Ids are cached for the life of the process: they last
    30 days at Meta's end, and a restart re-uploading is cheap.

    Returns None if the file is missing or the upload fails, and the caller
    sends the question without a picture. A visual aid is an aid; losing it
    must never cost a parent the question.
    """
    return _upload(media_path(name, MEDIA_DIR), name)


def upload_file(path: Path) -> str | None:
    """Meta's id for a voice note or video another chatbot sends (bots/*/), uploading it the first
    time. Only files inside the project are sent."""
    if not path.resolve().is_relative_to(ROOT.resolve()):
        return None
    return _upload(path, str(path))


def _upload(path: Path, name: str) -> str | None:
    if name in _MEDIA_IDS:
        return _MEDIA_IDS[name]
    kind = _MEDIA_TYPES.get(path.suffix.lower())
    if not kind or not path.is_file() or not LIVE:
        return None

    boundary = "----triage" + uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'.encode(),
        f'--{boundary}\r\nContent-Disposition: form-data; name="type"\r\n\r\n{kind}\r\n'.encode(),
        f'--{boundary}\r\nContent-Disposition: form-data; name="file";'
        f' filename="{path.name}"\r\nContent-Type: {kind}\r\n\r\n'.encode(),
        path.read_bytes(),
        f"\r\n--{boundary}--\r\n".encode(),
    ]
    request = urllib.request.Request(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/media",
        data=b"".join(parts),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        body = json.loads(_open(request, 30))
    except (urllib.error.HTTPError, OSError, json.JSONDecodeError) as exc:
        log.warning("picture upload failed", extra={"picture": name, "error": str(exc)})
        return None
    got = body.get("id")
    if got:
        _MEDIA_IDS[name] = got
    return got


# Waits before trying again when Meta could not be reached at all.
RETRY_AFTER = (0.5, 1.0, 2.0)
# Meta's limit on messages to one number in a short time ("pair rate limit hit", found on a
# phone test: 44 replies were lost). Sent again after these waits, in seconds; the webhook has
# already answered Meta, and the family's own messages wait their turn behind this one.
PAIR_LIMIT_CODE = "131056"
PAIR_LIMIT_WAITS = (4.0, 8.0, 16.0)


def _open(request: urllib.request.Request, timeout: float) -> bytes:
    """POST to Meta, trying again when the connection itself fails.

    Some networks drop connections to Meta outright; every reply in that state would otherwise be lost. Only a failure to connect or to send
    the request is tried again (URLError): Meta never received the message, so it cannot arrive
    twice. A refusal from Meta (HTTPError) or a timeout waiting for its answer is not retried."""
    for wait in (*RETRY_AFTER, None):
        try:
            return urllib.request.urlopen(request, timeout=timeout).read()  # noqa: S310 - a fixed https address
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as exc:
            if wait is None:
                raise
            log.warning("could not reach Meta, trying again", extra={"error": str(exc.reason), "after": wait})
            time.sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover - the loop returns or raises


def send(to: str, body: dict, store: SQLiteStore | None = None) -> bool:
    """POST one message to Meta. Prints instead when unconfigured. A message Meta does not
    accept is recorded in `store`, for System status and an alert. Its words are in Urdu for a
    family who chose Urdu. True if it went (or was only printed), False if it did not."""
    if store is not None:
        body = urdu.message(body, urdu.language_of(store, to))
    # Also English-and-Urdu messages sent before a language is chosen, and the menu.
    body = urdu.message_numbers(body)
    payload = {"messaging_product": "whatsapp", "to": to, **body}

    if VERBOSE and LIVE:
        _show("->", to, body)

    if not LIVE:
        _show("->", to, body)
        return True
    request = urllib.request.Request(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    for wait in (*PAIR_LIMIT_WAITS, None):
        try:
            _open(request, 15)
            return True
        except urllib.error.HTTPError as exc:
            error = exc.read().decode()[:300]
            if wait is not None and PAIR_LIMIT_CODE in error:
                # Too many messages to this one number just now (Meta's per-number limit): the
                # message was not sent, so waiting and sending it again cannot send it twice.
                log.warning(
                    "Meta's per-number limit, sending again shortly", extra={"family": masked(to), "after": wait}
                )
                time.sleep(wait)
                continue
            log.error("Meta refused a message", extra={"family": masked(to), "status": exc.code, "error": error})
            _record_failure(store, to, f"Meta error {exc.code}")
            return False
        except OSError as exc:
            log.error("could not reach Meta to send", extra={"family": masked(to), "error": str(exc)})
            _record_failure(store, to, "could not reach Meta")
            return False
    return False


def _record_failure(store: SQLiteStore | None, to: str, why: str) -> None:
    """A message the family never got. Shown under System status (health.py),
    so an administrator sees it and the family can be phoned."""
    if store is None:
        return
    try:
        store.audit("send_failed", channel=CHANNEL, sender_id=to, detail=why)
        store.add_alert(
            "send_failed",
            "A WhatsApp message could not be delivered",
            level="bad",
            detail=f"...{to[-4:]}: {why}. Phone the family.",
            sender_id=to,
            key=f"send_failed:{to}:{datetime.now(UTC):%Y-%m-%dT%H}",
        )
    except Exception:
        log.exception("could not record the failed send", extra={"family": masked(to)})


def _show(arrow: str, who: str, body: dict) -> None:
    """One message, as it reads to the person on the other end."""
    if body.get("type") == "text":
        lines = body["text"]["body"].split("\n")
    else:
        block = body.get("interactive", {})
        lines = [block.get("body", {}).get("text", "")]
        action = block.get("action", {})
        options = action.get("buttons") or [r for sec in action.get("sections", []) for r in sec.get("rows", [])]
        lines += [f"  [{o.get('reply', o).get('id')}] {o.get('reply', o).get('title')}" for o in options]
    text = "\n".join(line for i, line in enumerate(lines) if line.strip() or i == 0)
    log.info(f"{arrow} {masked(who)}: {text}")


def _aid(out: list, reply) -> None:
    """Queue what goes with a question, if it has it and it uploaded: a picture or a video clip
    (`image`), and the line read aloud (`audio`, an .ogg, which WhatsApp shows as a voice note).

    Both can be present, and both come before the words: a parent sees the picture, hears the
    question, and reads it. Either failing to upload costs them nothing - the question still
    goes out on its own, which is the rule for every aid.
    """
    for key in ("image", "audio"):
        name = reply.data.get(key)
        if not name:
            continue
        got = media_id(name)
        if got:
            kind = next((k for suffix, k in _AID_KIND.items() if name.lower().endswith(suffix)), "image")
            out.append({"type": kind, kind: {"id": got}})


def _tagged(token: str, option_id: str) -> str:
    """ "<token>.<answer>", inside WhatsApp's 256 characters for a button id."""
    return f"{token}.{option_id}"[:200] if token else option_id[:200]


def as_messages(replies, token: str = "") -> list[dict]:
    """Reply objects -> WhatsApp message bodies.

    A choice becomes buttons where WhatsApp allows them (three maximum) and
    a list beyond that. Everything else is plain text, and consecutive text
    is merged so a parent gets one message per turn rather than five
    notifications in a row.

    `token` is the state these questions are being asked in
    (conversation.state_token). It goes in front of every button's id, so a
    tap that arrives after the conversation has moved on can be told apart
    from an answer to the question actually on screen. Empty means no token,
    which is what the family's web app and the tests use.
    """
    out: list[dict] = []
    buffer: list[str] = []

    def flush():
        if buffer:
            out.append({"type": "text", "text": {"body": "\n\n".join(buffer)}})
            buffer.clear()

    for reply in replies:
        if reply.kind == "offer":
            # Show picture: its own small message. Anything waiting (a section heading)
            # goes first on its own, so the instruction can travel with the question.
            flush()
            _aid_rows = [
                {"type": "reply", "reply": {"id": _tagged(token, str(o["id"])), "title": o["label"][:20]}}
                for o in reply.data.get("options", [])
            ]
            out.append(
                {
                    "type": "interactive",
                    "interactive": {"type": "button", "body": {"text": reply.text}, "action": {"buttons": _aid_rows}},
                }
            )
        elif reply.kind == "choice" or reply.data.get("options"):
            # Whatever was said just before (a heading, an instruction, "Code
            # accepted.") goes in the same message as the question and its
            # buttons: one notification, not two. WhatsApp allows 1,024
            # characters in a button message.
            body = "\n\n".join([*buffer, reply.text])
            if buffer and len(body) <= 1024:
                buffer.clear()
            else:
                flush()
                body = reply.text
            options = reply.data.get("options", [])
            # A question's options are named ("yes"), and a name still means
            # the same thing if the button is tapped long after the question
            # has moved on. A child list is matched by position, so it keeps
            # sending the position - the ids there are database keys the
            # conversation layer does not accept.
            _aid(out, reply)
            named = reply.kind in ("question", "offer")
            rows = [
                {"id": _tagged(token, str(o["id"]) if named and o.get("id") else str(i + 1)), "title": o["label"][:24]}
                for i, o in enumerate(options)
            ]
            for row, o in zip(rows, options, strict=True):
                if o.get("description"):
                    row["description"] = o["description"][:72]
            if len(rows) <= 3 and not any("description" in r for r in rows):
                out.append(
                    {
                        "type": "interactive",
                        "interactive": {
                            "type": "button",
                            "body": {"text": body},
                            "action": {"buttons": [{"type": "reply", "reply": r} for r in rows]},
                        },
                    }
                )
                # Its picture or clip, offered on one button in a near-empty message just under it.
                offer = reply.data.get("offer")
                if offer:
                    out.append(
                        {
                            "type": "interactive",
                            "interactive": {
                                "type": "button",
                                "body": {"text": offer["text"]},
                                "action": {
                                    "buttons": [
                                        {
                                            "type": "reply",
                                            "reply": {"id": _tagged(token, str(o["id"])), "title": o["label"][:20]},
                                        }
                                        for o in offer["options"]
                                    ]
                                },
                            },
                        }
                    )
            else:
                out.append(
                    {
                        "type": "interactive",
                        "interactive": {
                            "type": "list",
                            "body": {"text": body},
                            "action": {"button": "Choose", "sections": [{"title": "Children", "rows": rows[:10]}]},
                        },
                    }
                )
        elif reply.kind == "picture":
            flush()
            _aid(out, reply)
        elif reply.kind == "question" and reply.data.get("image"):
            flush()
            _aid(out, reply)
            buffer.append(reply.text)
        elif reply.kind == "result":
            flush()
            place = reply.data.get("location")
            text = result_text(reply.data)
            if place:
                # The pin carries the address and opens the map: those two lines go.
                text = "\n".join(
                    ln for ln in text.split("\n") if place["address"] not in ln and not ln.startswith("https://")
                )
            out.append({"type": "text", "text": {"body": text}})
            if place:
                out.append(
                    {
                        "type": "location",
                        "location": {k: place[k] for k in ("latitude", "longitude", "name", "address")},
                    }
                )
        elif reply.kind == "understood":
            continue  # internal detail; the next question carries the thread
        elif reply.text:
            if reply.data.get("audio"):
                # A note read aloud (voice notes on): its voice note goes just before its words.
                flush()
                _aid(out, reply)
            buffer.append(reply.text)

    flush()
    return out


def result_text(data: dict) -> str:
    header, action = data["header"], data["action"]

    # The header and the action often say the same thing now that both
    # name Shalamar. Do not say it twice.
    # The recommendation and the section headings in bold (*...* in WhatsApp), so the one
    # line that matters stands out in a long message.
    def bold(t):
        return f"*{t.strip()}*" if t and t.strip() else t

    if data.get("footer"):
        return _agreed_result_text(data, bold)
    lines = [bold(header)] if action.lower().startswith(header.lower()) else [bold(header), "", action]
    if data.get("cautious"):
        lines += ["", "Some questions could not be answered, so this advice is cautious on purpose."]

    care = data.get("home_care")
    if care and care.get("steps"):
        lines += ["", bold(care["heading"])]
        lines += [f"- {s}" for s in care["steps"]]

    advice = data.get("advice")
    if advice and advice.get("signs"):
        lines += ["", bold(advice["heading"])]
        lines += [f"- {s}" for s in advice["signs"]]

    follow = data.get("follow_up")
    if follow:
        lines += [""] + follow["lines"]
    return "\n".join(lines)


def _section(heading: str, items: list[str]) -> list[str]:
    """A heading and its items; one item goes on the heading's own line ("*Why:* ...")."""
    if len(items) == 1:
        return [f"{heading} {items[0]}"]
    return [heading] + [f"- {s}" for s in items]


def _agreed_result_text(data: dict, bold) -> str:
    """The result in the agreed order (rulebook `result`): headline, what to do, why, the steps,
    when to go to emergency at once, one timing line, the contacts, on the way, go now, and
    "This is triage, not a diagnosis."."""
    head = f"{data['emoji']} {data['header']}" if data.get("emoji") else data["header"]
    lines = [bold(head)]
    for t in data.get("todo") or []:
        lines += [t]
    why = data.get("why")
    if why and why.get("items"):
        lines += ["", *_section(bold(why["heading"]), why["items"])]
    if data.get("cautious"):
        lines += ["", "Some questions could not be answered, so this advice is cautious on purpose."]
    care = data.get("home_care")
    if care and care.get("steps"):
        # One step goes on the heading's own line ("*At home:* ...").
        lines += ["", *_section(bold(care["heading"]), care["steps"])]
    advice = data.get("advice")
    if advice and advice.get("signs"):
        lines += ["", bold(advice["heading"])] + [f"- {s}" for s in advice["signs"]]
    follow = data.get("follow_up")
    if follow and follow.get("lines"):
        # The timing line belongs with when to come: no gap between them.
        lines += ([] if advice and advice.get("signs") else [""]) + follow["lines"]
    if data.get("action"):
        lines += ["", data["action"]]
    way = data.get("on_the_way")
    if way and way.get("steps"):
        lines += ["", *_section(bold(way["heading"]), way["steps"])]
    if data.get("go_now"):
        lines += ["", bold(data["go_now"])]
    lines += ["", data["footer"]]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Server
# ----------------------------------------------------------------------

# One lock per family. Two messages sent in quick succession arrive as two
# webhooks on two threads; without this the second could be answered before
# the first, against the wrong question. Different families still run in
# parallel - only one family's own messages wait for each other.
_FAMILY_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _family_lock(sender: str) -> threading.RLock:
    # Re-entrant: the check-in round holds it from its busy check to the first message, and
    # sending that message takes it again on the same thread.
    with _LOCKS_GUARD:
        return _FAMILY_LOCKS.setdefault(sender, threading.RLock())


def show_typing(wamid: str) -> None:
    """Mark the parent's message read and show "typing..." while the
    assistant works on a reply, so a pause does not look like silence.
    Cosmetic: a failure here is ignored."""
    if not LIVE or not wamid:
        return
    payload = {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": wamid,
        "typing_indicator": {"type": "text"},
    }
    request = urllib.request.Request(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with contextlib.suppress(urllib.error.HTTPError, OSError):
        urllib.request.urlopen(request, timeout=5).read()  # noqa: S310 - a fixed https address


def handle_message(conv: Conversation, message: dict) -> None:
    sender = message.get("from", "")
    if not sender:
        return
    with _family_lock(sender):
        _handle_message(conv, message)


# The router between the chatbots (src/shalamar/router.py), set by `main` when there is more than
# one. Without it every message goes to the paediatric chatbot, as before.
ROUTER: Router | None = None


def _handle_message(conv: Conversation, message: dict) -> None:
    store = conv.store
    sender = message.get("from", "")
    wamid = message.get("id", "")

    # Meta retries a webhook it thinks failed, so the same message can
    # arrive more than once. Replaying it would re-answer a question the
    # parent only answered once.
    if wamid and store.seen_message(wamid):
        log.info("a message Meta sent again was ignored", extra={"family": masked(sender)})
        return

    kind = message.get("type", "")
    if kind in IGNORED:
        return
    show_typing(wamid)
    if ROUTER is not None:
        ROUTER.handle(message, text_of(message))
        return
    _paediatrics(conv, message)


def _paediatrics(conv: Conversation, message: dict) -> None:
    """One message for the paediatric chatbot, answered and sent."""
    store = conv.store
    sender = message.get("from", "")
    kind = message.get("type", "")
    text = text_of(message)
    if VERBOSE and text is not None:
        log.info(f"<- {masked(sender)}: {text}")

    # A button tapped on a question this family has already moved past. WhatsApp leaves every
    # button tappable for ever, so without this an old tap is read as the answer to whatever is
    # on screen now (conversation.state_token). Checked before anything is handled: the state
    # here is the one the live question belongs to.
    here = state_token(store.get_conversation(CHANNEL, sender))
    tapped = tap_token(message)
    if tapped is not None and tapped != here:
        log.info("a button from an earlier question was tapped", extra={"family": masked(sender)})
        for body in as_messages(conv.stale_tap(CHANNEL, sender)):
            send(sender, body, store)
        return

    if text is None:
        replies = conv.unreadable(
            CHANNEL,
            sender,
            UNREAD.get(kind, "sent a message the chatbot cannot read"),
            UNSUPPORTED_ASK,
            urgent=UNSUPPORTED_URGENT,
        )
    elif store.get_conversation(CHANNEL, sender) is None:
        # First contact. The web UI opens a page and then sends a message,
        # so it gets a greeting and a question before the parent types
        # anything. WhatsApp has no such event: the first message IS the
        # parent's answer. Greeting them and discarding it would shift the
        # whole conversation by one - the child ends up named after
        # whatever they said next.
        # The opening line only for a family that can use the assistant. A
        # number that is not registered, or still has to send its code, gets
        # just that reply: introducing a service it cannot use is noise.
        record = store.enrolment(sender)
        can_use = not conv.require_enrolment or (
            acc.state_of(record) == acc.ACTIVE and (record or {}).get("consent") == "agreed"
        )
        opening = conv.greeting(CHANNEL, sender) if can_use else []
        intro = [r for r in opening if r.kind == "note"]
        rest = conv.handle(CHANNEL, sender, text)
        # A code sent as the first message is answered with the greeting
        # again; the opening line once is enough.
        replies = intro + [r for r in rest if not (r.kind == "note" and any(r.text == i.text for i in intro))]
    else:
        replies = conv.handle(CHANNEL, sender, text)

    _send_replies(conv, sender, replies)


def _send_replies(conv: Conversation, sender: str, replies: list) -> None:
    # The token is worked out after handling: the buttons now going out belong to the question
    # the family has just been moved to, not the one they have answered.
    for body in as_messages(replies, state_token(conv.store.get_conversation(CHANNEL, sender))):
        send(sender, body, conv.store)


def make_router(conv: Conversation):
    """The router between the paediatric and the diabetes chatbots, on the same number. The
    diabetes chatbot keeps its own database file next to the main one."""
    from diabetes_bot import DiabetesBot
    from shalamar.router import DIABETES, Router

    return Router(
        conv,
        {DIABETES: DiabetesBot(Path(conv.store.path).parent)},
        channel=CHANNEL,
        paediatrics=lambda message: _paediatrics(conv, message),
        paediatric_replies=lambda sender, replies: _send_replies(conv, sender, replies),
        send=lambda to, body: send(to, body, conv.store),
        upload=upload_file,
    )


CHECKIN_TEMPLATE = settings.get().whatsapp_checkin_template
CHECKIN_TEMPLATE_LANG = settings.get().whatsapp_checkin_template_lang


def _send_checkin_template(store: SQLiteStore, to: str, child_name: str) -> None:
    """A Meta-approved template, for a check-in more than 24 hours after the
    family last wrote (the only kind of message WhatsApp then allows). Raises if Meta did not
    take it, so the check-in becomes a call for staff instead of being recorded as sent."""
    went = send(
        to,
        {
            "type": "template",
            "template": {
                "name": CHECKIN_TEMPLATE,
                "language": {"code": CHECKIN_TEMPLATE_LANG},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": child_name}]}],
            },
        },
        store,
    )
    if not went:
        raise RuntimeError("Meta did not accept the check-in template")


def deliver_checkins(conv: Conversation, every: float = 30.0) -> None:
    """Send check-ins as they fall due (src/shalamar/checkins.py)."""
    from shalamar import checkins, medicine

    while True:
        try:

            def deliver(to, replies):
                with _family_lock(to):
                    # A check-in's buttons carry the state they were sent for too, so tapping
                    # yesterday's check-in does not answer today's question.
                    token = state_token(conv.store.get_conversation(CHANNEL, to))
                    # False if any message did not go, so the caller does not record it as sent.
                    # Every message is still tried: one that fails does not stop the rest.
                    went = True
                    for body in as_messages(replies, token):
                        went = send(to, body, conv.store) and went
                    return went

            def template(to, child_name):
                _send_checkin_template(conv.store, to, child_name)

            done = checkins.run_due(
                conv.store,
                conv,
                CHANNEL,
                deliver,
                template=template if CHECKIN_TEMPLATE else None,
                lock=_family_lock,
            )
            done += medicine.run_due(conv.store, conv, CHANNEL, deliver)
            for line in done:
                log.info("check-in", extra={"detail": line})
        except Exception:
            log.exception("check-ins could not be sent")
        time.sleep(every)


def deliver_outbox(conv: Conversation, every: float = 2.0) -> None:
    """Send messages staff chose in the admin view. The admin view runs in
    a different process, so it leaves them in the outbox for this one."""
    while True:
        try:
            for row in conv.store.take_outbox(CHANNEL):
                send(row["sender_id"], {"type": "text", "text": {"body": row["text"]}}, conv.store)
        except Exception:
            log.exception("staff messages could not be sent")
        time.sleep(every)


# ----------------------------------------------------------------------
# The webhook (FastAPI, served by uvicorn)
# ----------------------------------------------------------------------

router = APIRouter()


def create_app(conv: Conversation) -> FastAPI:
    """The webhook for this conversation: Meta's verification handshake, its messages, and /health."""
    app = FastAPI(title="Shalamar Triage - WhatsApp webhook", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.conv = conv
    health.install(app, "whatsapp")  # before the webhook, whose routes answer every address
    app.include_router(router)
    return app


@router.get("/{path:path}")
def verify(request: Request):
    # Meta's one-time subscription handshake.
    params = request.query_params
    mode = params.get("hub.mode", "")
    token = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge", "")
    # An empty token never verifies: a blank setting must not let anyone subscribe with "".
    if mode == "subscribe" and VERIFY_TOKEN and token == VERIFY_TOKEN:
        log.info("Meta verified the webhook")
        return PlainTextResponse(challenge)

    if mode or token:
        # Someone attempted verification and got it wrong. That is a
        # real misconfiguration and worth shouting about.
        log.warning("webhook verification refused: the verify token did not match WHATSAPP_VERIFY_TOKEN")
    # A bare GET with no verification parameters at all is not Meta.
    # A public tunnel URL is found by scanners within minutes, and a
    # stray browser tab does the same. Answered and ignored, rather
    # than filling the terminal with noise during a conversation.
    return PlainTextResponse("verification failed", status_code=403)


@router.post("/{path:path}")
async def receive(request: Request, background: BackgroundTasks):
    raw = await request.body()
    log.debug("callback from Meta", extra={"bytes": len(raw)})

    if not signature_ok(raw, request.headers.get("X-Hub-Signature-256")):
        log.warning("callback refused: its signature did not match WHATSAPP_APP_SECRET")
        return PlainTextResponse("bad signature", status_code=403)

    # Acknowledge immediately and work afterwards. Meta retries anything
    # not answered quickly, and handling a message (and sending its replies) can take seconds.
    background.add_task(process, request.app.state.conv, raw)
    return PlainTextResponse("ok")


def process(conv: Conversation, raw: bytes) -> None:
    """Everything after the acknowledgement. Runs in a worker thread."""
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        return

    found = messages_in(payload)
    if not found:
        # Delivery and read receipts arrive on the same hook. Saying so
        # is the difference between "Meta is not calling" and "Meta is
        # calling but this was not a message", which look identical
        # when nothing is logged.
        kinds = set()
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                kinds.update(change.get("value", {}).keys())
        log.debug("callback with no message", extra={"contained": ", ".join(sorted(kinds)) or "nothing recognised"})
        return

    for message in found:
        log.info("message received", extra={"family": masked(message.get("from", "")), "kind": message.get("type")})
        try:
            handle_message(conv, message)
        except Exception:
            import traceback

            log.exception("a message could not be handled", extra={"family": masked(message.get("from", ""))})
            traceback.print_exc()
            _could_not_answer(conv, message)


def _could_not_answer(conv: Conversation, message: dict) -> None:
    """A message that failed part-way still gets a reply - the "not available, call Shalamar or
    1122" line, already agreed in English and Urdu - and staff are asked to phone the family.
    Without this the family heard nothing, which looks like a broken chatbot or, worse, like
    being ignored with a sick child."""
    sender = message.get("from", "")
    if not sender:
        return
    # The alert and the reply are tried separately: if the reply fails too, staff still know.
    try:
        state = conv.store.get_conversation(CHANNEL, sender) or {}
        for programme in _failed_programmes(conv, sender):
            conv.store.add_alert(
                "error",
                "The chatbot could not answer a family's message: please phone them",
                level="bad",
                sender_id=sender,
                child_id=state.get("child_id") if programme == PAEDIATRICS else None,
                assessment_id=state.get("assessment_id") if programme == PAEDIATRICS else None,
                key=f"could_not_answer:{programme}:{message.get('id', '')}",
                programme=programme,
            )
    except Exception:
        log.exception("staff could not be alerted", extra={"family": masked(sender)})
    try:
        send(sender, {"type": "text", "text": {"body": conv.engine.rules["availability"]["paused_all"]}}, conv.store)
    except Exception:
        log.exception("the could-not-answer reply failed too", extra={"family": masked(sender)})


def _failed_programmes(conv: Conversation, sender: str) -> list[str]:
    """Whose staff hear of a failed message: the programme of the chatbot it was handed to, or,
    if it failed before reaching one, every programme the number is registered for (paediatrics
    for a number registered for none)."""
    bot = ROUTER.working_on(sender) if ROUTER is not None else PAEDIATRICS
    if bot:
        return [bot]
    return sorted(conv.store.programmes(sender)) or [PAEDIATRICS]


def main() -> None:
    """Run the WhatsApp webhook (uv run shalamar-whatsapp, or python -m shalamar.whatsapp)."""
    logs.setup("whatsapp")
    log.info(
        "WhatsApp webhook starting",
        extra={
            "url": f"http://{HOST}:{PORT}",
            "mode": "live: sending to Meta" if LIVE else "test: logging instead of sending",
            "signature_check": "on" if APP_SECRET else "off (no app secret set)",
            "show_messages": "on" if VERBOSE else "off",
        },
    )
    if LIVE and not APP_SECRET:
        # Sending to families with no signature check means anyone who finds the webhook address
        # can post messages into a family's chat. Refused rather than
        # warned about: a warning in a log nobody reads is how it would reach families.
        log.error(
            "not starting: WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID are set but WHATSAPP_APP_SECRET is not. "
            "Copy the App secret from Meta (App settings > Basic) into .env."
        )
        raise SystemExit(1)
    conv = make_conversation()
    global ROUTER
    ROUTER = make_router(conv)
    app = create_app(conv)
    threading.Thread(target=deliver_outbox, args=(conv,), daemon=True).start()
    threading.Thread(target=deliver_checkins, args=(conv,), daemon=True).start()
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", log_config=None)


if __name__ == "__main__":
    main()
