"""
WhatsApp adapter: Meta Cloud API <-> the conversation engine.

    uv run python -m shalamar.whatsapp          # listens on 127.0.0.1:8001

`create_app(router)` builds the webhook for the router in front of the chatbots (and its database),
as `shalamar.web.create_app` does for the staff pages: nothing is opened when this module is
imported, so tests and tools build their own (`make_router`).

This is the second adapter, and it exists to be thin. It receives Meta's
webhooks, pulls (phone number, text) out of them, calls the same
router (src/shalamar/router.py), which hands it to the right chatbot, and posts the replies back. It contains no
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
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, BackgroundTasks, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split

from shalamar import bot_states, health, logs, medicine, plug, settings, translation, voice
from shalamar.items import REPLY, from_json, split_tap, words_of
from shalamar.logs import masked
from shalamar.paths import ROOT
from shalamar.router import COULD_NOT_ANSWER, NOT_AVAILABLE, alert_programmes
from shalamar.store import PlatformStore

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


def statuses_in(payload: dict) -> list[dict]:
    """The reports in Meta's envelope on messages it had accepted: sent, delivered, read or failed."""
    return [
        status
        for entry in payload.get("entry", [])
        for change in entry.get("changes", [])
        for status in change.get("value", {}).get("statuses", [])
        if status.get("id") and status.get("recipient_id")
    ]


def failures_in(payload: dict) -> list[dict]:
    """The reports in Meta's envelope that a message it had accepted did not reach the family."""
    return [status for status in statuses_in(payload) if status.get("status") == "failed"]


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
        token, answer = split_tap(reply.get("id") or "")
        if token:
            return answer
        return answer or reply.get("title")
    if kind == "button":
        return message.get("button", {}).get("text", "")
    return None


# Not messages from the parent: an emoji on one of the chatbot's messages, the chat being
# opened for the first time, a number change. Answering them would be noise.
IGNORED = {"reaction", "request_welcome", "system"}


# ----------------------------------------------------------------------
# Outgoing
# ----------------------------------------------------------------------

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
    # attachment. The recordings (languages/<code>/audio/) are made so.
    ".ogg": "audio/ogg",
}


def upload_file(path: Path) -> str | None:
    """Meta's id for a picture, clip or voice note a chatbot sends, uploading it the first time.

    Meta will not send a file by local path, and a link would have to be publicly reachable -
    which would put clinical illustrations on an open URL for anyone to hotlink. Uploading instead
    keeps them inside the WhatsApp account. Ids are kept for the life of the process: they last 30
    days at Meta's end, and a restart uploading again is cheap.

    None if the file is neither inside the project nor a joined voice note (voice.notes_dir, beside
    the database, which may be kept elsewhere), is missing, or the upload fails: the message then
    goes without it (src/shalamar/items.py). Losing an aid must never cost a parent the words."""
    where = path.resolve()
    if not (
        where.is_relative_to(ROOT.resolve())
        or where.is_relative_to(voice.notes_dir(settings.get().triage_db).resolve())
    ):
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


def send(to: str, body: dict, store: PlatformStore | None = None) -> bool:
    """POST one message to Meta. Prints instead when unconfigured. A message Meta does not
    accept is recorded in `store`, for System status and an alert. Its words are in the language
    the family chose. True if it went (or was only printed), False if it did not."""
    if store is not None:
        body = translation.message(body, translation.language_of(store, to))
    # Also messages in every language, sent before a language is chosen, and the menu.
    body = translation.message_numbers(body)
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


# Meta's code for a message sent more than 24 hours after the family's last one, without a template.
OVER_24_HOURS = 131047


def failed_later(store: PlatformStore, status: dict) -> None:
    """Meta accepted a message and reports now that it did not arrive: recorded and alerted as one it
    refused, and shown on its case. Which one it was goes with every message of a reply (items.REPLY); a
    medicine reminder, which has an id of its own, is no longer shown as sent."""
    to = status["recipient_id"]
    code = next((e.get("code") for e in status.get("errors", [])), "unknown")
    about = status.get("biz_opaque_callback_data", "")
    # The round that sent it may still be writing it down as sent.
    with _family_lock(to):
        if store.seen_message(f"failed:{status['id']}"):
            return  # Meta sends a report again when unsure it was received
        log.error("a message did not arrive", extra={"family": masked(to), "error": code})
        reply = about.startswith(REPLY)
        course = medicine.not_delivered(store, about) if about and not reply else None
        what = "medicine reminder not delivered" if course else "not delivered"
        why = "over 24 hours since their last message" if code == OVER_24_HOURS else f"WhatsApp error {code}"
        if reply:
            _show_on_case(store, about, why)
        elif course:
            words = f"Medicine reminder: {course['medicine']}"
            store.log_not_sent(CHANNEL, to, words, why, case_ref=course["case_ref"], programme=course["programme"])
        _record_failure(store, to, f"{what} ({why})", [course["programme"]] if course else None)


def _show_on_case(store: PlatformStore, about: str, why: str) -> None:
    """The message of a kept reply that never arrived, on the case it was about."""
    kept, _, place = about.removeprefix(REPLY).partition(":")
    row = store.reply(int(kept)) if kept.isdigit() and place.isdigit() else None
    items = from_json(row["items"]) if row and row["case_ref"] else []
    if row and int(place) < len(items):
        words = words_of(items[int(place)])
        store.log_not_sent(CHANNEL, row["sender_id"], words, why, case_ref=row["case_ref"], programme=row["programme"])


def _record_failure(store: PlatformStore | None, to: str, why: str, programmes: list[str] | None = None) -> None:
    """A message the family never got. Shown under System status (health.py),
    so an administrator sees it and the family can be phoned: by staff of `programmes`, or of every
    one of the number's."""
    if store is None:
        return
    try:
        store.audit("send_failed", channel=CHANNEL, sender_id=to, detail=why)
        alert_programmes(
            store,
            programmes or sorted(store.programmes(to)),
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


# The lock above keeps one family's messages apart, but not in order: two webhooks are picked up by
# two workers, and the later message's worker may reach the lock first. So a message first waits,
# outside the lock, while one the family sent before it is still being handled, up to this long (then
# it goes ahead, so a stuck one never holds the family up for good).
EARLIER_WAIT_S = 10.0
_EARLIER_POLL_S = 0.05


def _sent_at(message: dict) -> int | None:
    try:
        return int(message["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None


def _wait_for_earlier(router: Router, message: dict) -> None:
    sender, wamid, sent_at = message.get("from", ""), message.get("id", ""), _sent_at(message)
    deadline = time.monotonic() + EARLIER_WAIT_S
    while router.store.sent_earlier_waiting(sender, wamid, sent_at):
        if time.monotonic() >= deadline:
            log.warning("a message went ahead of an earlier one still being handled",
                        extra={"family": masked(sender)})  # fmt: skip
            return
        time.sleep(_EARLIER_POLL_S)


def handle_message(router: Router, message: dict) -> None:
    sender = message.get("from", "")
    if not sender:
        return
    _wait_for_earlier(router, message)
    with _family_lock(sender):
        _handle_message(router, message)


# The router the service answers with (src/shalamar/router.py), set by `main`: for the alert and
# reply when a message fails part-way (`_could_not_answer`).
ROUTER: Router | None = None


def _handle_message(router: Router, message: dict) -> None:
    store = router.store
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
    text = text_of(message)
    if VERBOSE and text is not None:
        log.info(f"<- {masked(sender)}: {text}")
    router.send_waiting(sender)  # a reply left from before a stop goes first
    router.handle(message, text)


def make_router(
    store: PlatformStore, chatbots: Sequence[plug.Loaded] | None = None, *, require_enrolment: bool | None = None
):
    """The router in front of the chatbots on the shared number: those listed in CHATBOTS, each
    loaded on its own (src/shalamar/plug.py) with the platform's store, or `chatbots` as given
    (tests). Each keeps its own files in the database's folder."""
    from shalamar.router import Router

    left_out: list[plug.LeftOut] = []
    if chatbots is None:
        chatbots, left_out = plug.load(plug.listed(settings.get().chatbots), Path(store.path).parent, platform=store)
    return Router(
        store,
        [(one.description, one.bot) for one in chatbots],
        left_out=left_out,
        channel=CHANNEL,
        send=lambda to, body: send(to, body, store),
        upload=upload_file,
        require_enrolment=REQUIRE_ENROLMENT if require_enrolment is None else require_enrolment,
        lock=_family_lock,
        template=(lambda to, words: _send_checkin_template(store, to, words)) if CHECKIN_TEMPLATE else None,
    )


CHECKIN_TEMPLATE = settings.get().whatsapp_checkin_template
CHECKIN_TEMPLATE_LANG = settings.get().whatsapp_checkin_template_lang


def _send_checkin_template(store: PlatformStore, to: str, child_name: str) -> None:
    """A Meta-approved template, for a chatbot's message more than 24 hours after the family last
    wrote (the only kind of message WhatsApp then allows): the check-in template, with one line of
    the chatbot's words (the child's name). Raises if Meta did not take it, so the chatbot can ask
    staff to phone instead of recording it as sent."""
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


def deliver_outbox(store: PlatformStore, every: float = 2.0, router: Router | None = None) -> None:
    """Send messages staff chose in the admin view. The admin view runs in
    a different process, so it leaves them in the outbox for this one. A recorded line among them is
    read aloud first, as every message is (router._aloud); what staff typed themselves has no
    recording and goes as words only."""
    while True:
        try:
            for row in store.outbox_waiting(CHANNEL):
                try:
                    if router is not None:
                        for spoken in router._aloud(row["sender_id"], row["text"]):
                            send(row["sender_id"], spoken, store)
                    send(row["sender_id"], {"type": "text", "text": {"body": row["text"]}}, store)
                except Exception:
                    log.exception("a staff message could not be sent", extra={"family": masked(row["sender_id"])})
                store.outbox_sent(row["id"])
        except Exception:
            log.exception("staff messages could not be read")
        time.sleep(every)


# ----------------------------------------------------------------------
# The webhook (FastAPI, served by uvicorn)
# ----------------------------------------------------------------------

webhook = APIRouter()


def create_app(router: Router) -> FastAPI:
    """The webhook for this router: Meta's verification handshake, its messages, and /health."""
    app = FastAPI(title="Shalamar Triage - WhatsApp webhook", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.router, app.state.store = router, router.store
    health.install(app, "whatsapp", lambda: bool(router.bots))  # before the webhook, whose routes answer every address
    app.include_router(webhook)
    return app


@webhook.get("/{path:path}")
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


@webhook.post("/{path:path}")
async def receive(request: Request, background: BackgroundTasks):
    raw = await request.body()
    log.debug("callback from Meta", extra={"bytes": len(raw)})

    if not signature_ok(raw, request.headers.get("X-Hub-Signature-256")):
        log.warning("callback refused: its signature did not match WHATSAPP_APP_SECRET")
        return PlainTextResponse("bad signature", status_code=403)

    # Written down first: once Meta is told "received" it never sends the message again, so a
    # service killed before handling it must know, when it starts, whom it left without an answer.
    arrived = [(m["id"], m["from"], _sent_at(m)) for m in _to_handle(raw) if m.get("id") and m.get("from")]
    if arrived:
        try:
            await run_in_threadpool(request.app.state.store.note_arrived, arrived)
        except Exception:
            log.exception("messages could not be written down: Meta is asked to send them again")
            return PlainTextResponse("try again", status_code=503)

    # Acknowledge immediately and work afterwards. Meta retries anything
    # not answered quickly, and handling a message (and sending its replies) can take seconds.
    background.add_task(process, request.app.state.router, raw)
    return PlainTextResponse("ok")


def _to_handle(raw: bytes) -> list[dict]:
    """The messages in a callback that get an answer (not a reaction, nor a delivery receipt)."""
    try:
        return [m for m in messages_in(json.loads(raw or b"{}")) if m.get("type") not in IGNORED]
    except json.JSONDecodeError:
        return []


def process(router: Router, raw: bytes) -> None:
    """Everything after the acknowledgement. Runs in a worker thread."""
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        return

    for status in statuses_in(payload):
        if status.get("status") == "delivered":
            log.info("a message was delivered", extra={"family": masked(status["recipient_id"])})
    for status in failures_in(payload):
        try:
            failed_later(router.store, status)
        except Exception:
            log.exception("a report of a failed message could not be kept")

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
            handle_message(router, message)
        except Exception:
            import traceback

            log.exception("a message could not be handled", extra={"family": masked(message.get("from", ""))})
            traceback.print_exc()
            _could_not_answer(router, message)
        _finished_with(router, [message.get("id", "")])


def after_a_stop(router: Router, cut_off: dict[str, list[str]], waiting: Sequence[str]) -> None:
    """What the service was stopped in the middle of, as it starts again. Families whose answer was
    saved but not sent (`waiting`) get it now (Router.send_waiting). Those whose message was not
    answered (`cut_off`) are told once that the chatbot was not available and what to do in an
    emergency, and staff are asked to phone: its words were not kept, so it cannot be answered."""
    for sender in dict.fromkeys([*waiting, *cut_off]):
        with _family_lock(sender):
            try:
                router.send_waiting(sender)
            except Exception:
                log.exception("a kept reply could not be sent", extra={"family": masked(sender)})
            still = router.store.cut_off().get(sender, [])  # one whose answer has gone is crossed off
            message_ids = [m for m in cut_off.get(sender, []) if m in still]
            if not message_ids:
                continue
            log.warning("messages were cut off by a stop",
                        extra={"family": masked(sender), "messages": len(message_ids)})  # fmt: skip
            _could_not_answer(router, {"from": sender, "id": message_ids[-1]})
        _finished_with(router, message_ids)


def _finished_with(router: Router, message_ids: list[str]) -> None:
    try:
        router.store.arrived_done(message_ids)
    except Exception:  # it is answered already: at worst, answered as cut off at the next start
        log.exception("a handled message could not be crossed off")


def _could_not_answer(router: Router, message: dict) -> None:
    """A message the platform failed on part-way (a chatbot's own failure is answered where it
    happens, src/shalamar/router.py) still gets a reply - the platform's "not available" line - and
    staff are asked to phone the family: of the chatbot it was handed to, else of every programme
    of the number. Without this the family heard nothing, which looks like a broken chatbot or,
    worse, like being ignored."""
    sender = message.get("from", "")
    if not sender:
        return
    # The alert and the reply are tried separately: if the reply fails too, staff still know.
    try:
        bot = router.working_on(sender)
        alert_programmes(
            router.store,
            [bot] if bot else sorted(router.store.programmes(sender)),
            "error",
            COULD_NOT_ANSWER,
            level="bad",
            sender_id=sender,
            key=f"could_not_answer:{message.get('id', '')}",
        )
    except Exception:
        log.exception("staff could not be alerted", extra={"family": masked(sender)})
    try:
        send(sender, {"type": "text", "text": {"body": NOT_AVAILABLE}}, router.store)
    except Exception:
        log.exception("the could-not-answer reply failed too", extra={"family": masked(sender)})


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
    if bool(TOKEN) != bool(PHONE_NUMBER_ID):
        # One without the other is a setting lost from .env, never meant: the service would run in
        # test mode, and families would hear nothing.
        missing = "WHATSAPP_PHONE_NUMBER_ID" if TOKEN else "WHATSAPP_TOKEN"
        log.error(
            f"not starting: {missing} is not set. Set WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID, or leave both blank."
        )
        raise SystemExit(1)
    if LIVE and not APP_SECRET:
        # Sending to families with no signature check means anyone who finds the webhook address
        # can post messages into a family's chat. Refused rather than
        # warned about: a warning in a log nobody reads is how it would reach families.
        log.error(
            "not starting: WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID are set but WHATSAPP_APP_SECRET is not. "
            "Copy the App secret from Meta (App settings > Basic) into .env."
        )
        raise SystemExit(1)
    if not plug.listed(settings.get().chatbots):
        # No chatbot named at all is a setting left empty (an older .env), never meant: families
        # would get nothing useful and staff no alert. Refused, as above.
        log.error("not starting: CHATBOTS is empty. Name the chatbots this service runs in .env, as .env.example does.")
        raise SystemExit(1)
    store = PlatformStore()
    global ROUTER
    ROUTER = make_router(store)
    ROUTER.states.publish(Path(store.path).parent / bot_states.FILE)  # for System status
    app = create_app(ROUTER)
    threading.Thread(target=deliver_outbox, args=(store, 2.0, ROUTER), daemon=True).start()
    # Read before the service takes new messages, so none of those is taken for one cut off.
    cut_off, waiting = store.cut_off(), store.numbers_waiting(CHANNEL)
    if cut_off or waiting:
        threading.Thread(target=after_a_stop, args=(ROUTER, cut_off, waiting), daemon=True).start()
    ROUTER.run_rounds()  # each chatbot's check-ins and reminders (Bot.due)
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", log_config=None)


if __name__ == "__main__":
    main()
