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
from shalamar import health, logs, settings, urdu
from shalamar.conversation import Conversation
from shalamar.engine import Engine
from shalamar.items import split_tap
from shalamar.logs import masked
from shalamar.paediatric_description import DESCRIPTION as PAEDIATRIC_DESCRIPTION
from shalamar.paediatric_description import PROGRAMME as PAEDIATRICS
from shalamar.paths import ROOT
from shalamar.router import COULD_NOT_ANSWER, alert_programmes, tap_of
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


# The state a tapped button was sent for (src/shalamar/items.py), or None.
tap_token = tap_of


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
    # attachment. The voice notes in media/audio/ are made so.
    ".ogg": "audio/ogg",
}


def upload_file(path: Path) -> str | None:
    """Meta's id for a picture, clip or voice note a chatbot sends, uploading it the first time.

    Meta will not send a file by local path, and a link would have to be publicly reachable -
    which would put clinical illustrations on an open URL for anyone to hotlink. Uploading instead
    keeps them inside the WhatsApp account. Ids are kept for the life of the process: they last 30
    days at Meta's end, and a restart uploading again is cheap.

    None if the file is not inside the project, is missing, or the upload fails: the message then
    goes without it (src/shalamar/items.py). Losing an aid must never cost a parent the words."""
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
        alert_programmes(
            store,
            sorted(store.programmes(to)),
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


def handle_message(conv: Conversation, message: dict) -> None:
    sender = message.get("from", "")
    if not sender:
        return
    with _family_lock(sender):
        _handle_message(conv, message)


# The router in front of the chatbots (src/shalamar/router.py), set by `main`. Without it (tests,
# tools) one is made for the conversation handed in, so sign-up always comes first.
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
    text = text_of(message)
    if VERBOSE and text is not None:
        log.info(f"<- {masked(sender)}: {text}")
    (ROUTER or make_router(conv)).handle(message, text)


def _send_replies(conv: Conversation, sender: str, replies: list) -> bool:
    """The paediatric chatbot's replies, sent as every chatbot's are (Router.send_replies)."""
    return (ROUTER or make_router(conv)).send_replies(sender, replies)


def make_router(conv: Conversation):
    """The router in front of the chatbots on the shared number: the paediatric chatbot and those
    listed in CHATBOTS, each loaded on its own (src/shalamar/plug.py). Each keeps its own files in
    the main database's folder."""
    from shalamar import plug
    from shalamar.router import Router

    loaded, left_out = plug.load(
        plug.listed(settings.get().chatbots),
        Path(conv.store.path).parent,
        taken={PAEDIATRICS},
        taken_prefixes={PAEDIATRIC_DESCRIPTION.case_prefix},
    )
    return Router(
        conv,
        [(one.description, one.bot) for one in loaded],
        left_out=left_out,
        channel=CHANNEL,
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
                    # yesterday's check-in does not answer today's question. False if any message
                    # did not go, so the caller does not record it as sent; every message is still
                    # tried: one that fails does not stop the rest.
                    return _send_replies(conv, to, replies)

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
    """A message that failed part-way still gets a reply - the chatbot's own "not available" line
    (src/shalamar/plug.py) - and staff are asked to phone the family. Without this the family
    heard nothing, which looks like a broken chatbot or, worse, like being ignored."""
    sender = message.get("from", "")
    if not sender:
        return
    # The alert and the reply are tried separately: if the reply fails too, staff still know.
    try:
        state = conv.store.get_conversation(CHANNEL, sender) or {}
        bot = ROUTER.working_on(sender) if ROUTER is not None else PAEDIATRICS
        for_child = bot == PAEDIATRICS
        alert_programmes(
            conv.store,
            [bot] if bot else sorted(conv.store.programmes(sender)),
            "error",
            COULD_NOT_ANSWER,
            level="bad",
            sender_id=sender,
            child_id=state.get("child_id") if for_child else None,
            assessment_id=state.get("assessment_id") if for_child else None,
            key=f"could_not_answer:{message.get('id', '')}",
        )
    except Exception:
        log.exception("staff could not be alerted", extra={"family": masked(sender)})
    try:
        line = ROUTER.unavailable_line(sender) if ROUTER is not None else PAEDIATRIC_DESCRIPTION.unavailable_line
        send(sender, {"type": "text", "text": {"body": line}}, conv.store)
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
