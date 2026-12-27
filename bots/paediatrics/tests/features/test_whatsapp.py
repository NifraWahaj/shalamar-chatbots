"""
WhatsApp adapter, tested against Meta's real payload shapes.

    uv run pytest tests/features/test_whatsapp.py

No Meta account, token or network needed. The payloads below are the
documented Cloud API webhook format, so the adapter can be verified before
any credentials exist - and if it later fails against the real thing, the
difference is in the payload, not the logic.
"""

import contextlib
import io
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

from helpers import app_conversation, as_messages, paediatric_loaded, router_for

from shalamar import router, whatsapp
from shalamar.media import media_path
from shalamar.replies import Reply
from shalamar.store import PlatformStore
from shalamar_paediatrics.conversation import flow as conversation
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore
from shalamar_paediatrics.wording import items as paediatric_items


def envelope(message: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "0",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "1"},
                            "messages": [message],
                        },
                    }
                ],
            }
        ],
    }


TEXT = envelope(
    {
        "from": "923001234567",
        "id": "wamid.TEXT1",
        "timestamp": "1",
        "type": "text",
        "text": {"body": "my baby has a cough"},
    }
)

BUTTON = envelope(
    {
        "from": "923001234567",
        "id": "wamid.BTN1",
        "timestamp": "2",
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": "2", "title": "Bilal"}},
    }
)

LIST = envelope(
    {
        "from": "923001234567",
        "id": "wamid.LST1",
        "timestamp": "3",
        "type": "interactive",
        "interactive": {"type": "list_reply", "list_reply": {"id": "1", "title": "Ayesha"}},
    }
)

IMAGE = envelope(
    {
        "from": "923001234567",
        "id": "wamid.IMG1",
        "timestamp": "4",
        "type": "image",
        "image": {"id": "media-1", "mime_type": "image/jpeg"},
    }
)

# A delivery receipt. Same webhook, no message - must not be treated as one.
STATUS = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "id": "0",
            "changes": [
                {
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "1"},
                        "statuses": [{"id": "wamid.TEXT1", "status": "delivered", "recipient_id": "923001234567"}],
                    },
                }
            ],
        }
    ],
}


def test_whatsapp(check, tmp_path, monkeypatch):

    check("text message is found", len(whatsapp.messages_in(TEXT)), 1)
    check("delivery receipt yields no message", len(whatsapp.messages_in(STATUS)), 0)
    check("text is read", whatsapp.text_of(whatsapp.messages_in(TEXT)[0]), "my baby has a cough")
    check("button reply becomes its option number", whatsapp.text_of(whatsapp.messages_in(BUTTON)[0]), "2")
    check("list reply becomes its option number", whatsapp.text_of(whatsapp.messages_in(LIST)[0]), "1")
    quick = {"from": "923001234567", "id": "wamid.QR1", "type": "button", "button": {"text": "Yes, better"}}
    check("a tap on a check-in template's button is read as its words", whatsapp.text_of(quick), "Yes, better")
    check("image has no text, so is handled separately", whatsapp.text_of(whatsapp.messages_in(IMAGE)[0]), None)

    # consecutive notes merge into one notification
    msgs = as_messages([Reply("note", "One"), Reply("note", "Two"), Reply("question", "Three?")])
    check("consecutive text merges into one message", len(msgs), 1)
    check("merged in order", msgs[0]["text"]["body"], "One\n\nTwo\n\nThree?")

    # three options -> buttons
    three = as_messages(
        [
            Reply(
                "choice",
                "Who?",
                {
                    "options": [
                        {"id": "a", "label": "Ayesha"},
                        {"id": "b", "label": "Bilal"},
                        {"id": "c", "label": "Someone else"},
                    ]
                },
            )
        ]
    )
    check("three options use buttons", three[0]["interactive"]["type"], "button")

    # four options exceeds WhatsApp's button limit -> list
    four = as_messages(
        [
            Reply(
                "choice",
                "Who?",
                {
                    "options": [
                        {"id": "a", "label": "Ayesha"},
                        {"id": "b", "label": "Bilal"},
                        {"id": "c", "label": "Zara"},
                        {"id": "d", "label": "Someone else"},
                    ]
                },
            )
        ]
    )
    check("four options fall back to a list", four[0]["interactive"]["type"], "list")
    check(
        "option ids are positions the engine understands",
        [x["id"] for x in four[0]["interactive"]["action"]["sections"][0]["rows"]],
        ["1", "2", "3", "4"],
    )

    # signature checking
    check("no secret configured means no signature required", whatsapp.signature_ok(b"{}", None), True)
    monkeypatch.setattr(whatsapp, "APP_SECRET", "s3cret")
    check("a missing signature rejected", whatsapp.signature_ok(b"{}", None), False)
    check("wrong signature rejected", whatsapp.signature_ok(b"{}", "sha256=deadbeef"), False)
    import hashlib
    import hmac as _h

    good = _h.new(b"s3cret", b"{}", hashlib.sha256).hexdigest()
    check("correct signature accepted", whatsapp.signature_ok(b"{}", "sha256=" + good), True)
    monkeypatch.setattr(whatsapp, "APP_SECRET", "")

    check(
        "a voice note or photo gets the emergency line",
        "Shalamar emergency now or call 1122" in f"{conversation.UNSUPPORTED_ASK}\n\n{conversation.UNSUPPORTED_URGENT}",
        True,
    )

    # The webhook itself, served the way it runs live (FastAPI on uvicorn).
    import socket
    import threading
    import time
    import urllib.error
    import urllib.request

    import uvicorn

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    conv = app_conversation(tmp_path / "whatsapp.db")
    srv = uvicorn.Server(
        uvicorn.Config(whatsapp.create_app(router_for(conv)), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"

    def hit(path, body=None, headers=None):
        req = urllib.request.Request(
            base + path, data=body, headers=headers or {}, method="POST" if body is not None else "GET"
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    token = whatsapp.VERIFY_TOKEN
    check(
        "Meta's handshake with the right token echoes the challenge",
        hit(f"/webhook?hub.mode=subscribe&hub.verify_token={token}&hub.challenge=42"),
        (200, "42"),
    )
    check(
        "a wrong token is refused",
        hit("/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=42")[0],
        403,
    )
    check(
        "an empty token is refused",
        hit("/webhook?hub.mode=subscribe&hub.verify_token=&hub.challenge=42")[0],
        403,
    )
    check("a bare visit (a scanner, a stray tab) is refused too", hit("/")[0], 403)
    receipt = json.dumps({"entry": [{"changes": [{"value": {"statuses": []}}]}]}).encode()
    check("a callback is acknowledged at once", hit("/webhook", receipt), (200, "ok"))
    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append(to))
    check("a parent's message is acknowledged", hit("/webhook", json.dumps(TEXT).encode()), (200, "ok"))
    deadline = time.time() + 5
    while not sent and time.time() < deadline:
        time.sleep(0.05)
    check("and answered, from this app's own conversation", sent[:1], ["923001234567"])
    check(
        "whose database recorded it (so a retry is not answered twice)",
        conv.store.db.execute("SELECT COUNT(*) FROM seen_message WHERE id='wamid.TEXT1'").fetchone()[0],
        1,
    )
    monkeypatch.setattr(whatsapp, "APP_SECRET", "s3cret")
    check(
        "with a secret set, a forged callback is refused",
        hit("/webhook", receipt, {"X-Hub-Signature-256": "sha256=deadbeef"})[0],
        403,
    )
    srv.should_exit = True


# ---- sending to Meta, with Meta's side replaced ------------------------------------------------

PHONE = "923001234567"


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def read(self):
        return self.body


def fake_meta(monkeypatch, *, body=b'{"messages": [{"id": "wamid.OUT"}]}', error=None):
    """Meta's Graph API stood in for: every request is kept, and answered with `body` or `error`."""
    calls = []

    def urlopen(request, timeout=None):
        calls.append(request)
        if error is not None:
            raise error
        return FakeResponse(body)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return calls


def go_live(monkeypatch):
    """As the service runs with a token and sender id set."""
    monkeypatch.setattr(whatsapp, "LIVE", True)
    monkeypatch.setattr(whatsapp, "TOKEN", "tok")
    monkeypatch.setattr(whatsapp, "PHONE_NUMBER_ID", "555")


def refused(code=400, why=b'{"error": {"message": "template not approved"}}'):
    return urllib.error.HTTPError("https://graph.facebook.com", code, "Bad Request", {}, io.BytesIO(why))


def test_sending(check, tmp_path, monkeypatch, caplog):
    store = SQLiteStore(tmp_path / "send.db")
    calls = fake_meta(monkeypatch)
    hello = {"type": "text", "text": {"body": "Hello"}}

    with caplog.at_level(logging.INFO, logger="shalamar.whatsapp"):
        whatsapp.send(PHONE, hello, store)
    check("with no token nothing is sent to Meta", calls, [])
    check("the message is logged instead", any("Hello" in r.getMessage() for r in caplog.records), True)
    check("and the number only by its last four digits", any(PHONE in r.getMessage() for r in caplog.records), False)

    caplog.clear()
    go_live(monkeypatch)
    monkeypatch.setattr(whatsapp, "VERBOSE", True)
    with caplog.at_level(logging.INFO, logger="shalamar.whatsapp"):
        whatsapp.send(PHONE, hello, store)
    check(
        "live with messages shown: sent and also logged",
        (len(calls), caplog.records[0].getMessage()),
        (1, "-> ...4567: Hello"),
    )
    monkeypatch.setattr(whatsapp, "VERBOSE", False)
    calls.clear()

    whatsapp.send(PHONE, hello, store)
    check("live, one request to Meta", len(calls), 1)
    check(
        "to this number's messages address",
        calls[0].full_url,
        f"https://graph.facebook.com/{whatsapp.GRAPH_VERSION}/555/messages",
    )
    check("with the token", calls[0].get_header("Authorization"), "Bearer tok")
    check(
        "carrying the message as Meta expects it",
        json.loads(calls[0].data),
        {"messaging_product": "whatsapp", "to": PHONE, "type": "text", "text": {"body": "Hello"}},
    )
    check("a message Meta accepts raises no alert", store.alerts(), [])

    fake_meta(monkeypatch, error=refused())
    with caplog.at_level(logging.ERROR, logger="shalamar.whatsapp"):
        whatsapp.send(PHONE, hello, store)
    alerts = store.alerts()
    check("a message Meta refuses raises one alert", [a["kind"] for a in alerts], ["send_failed"])
    check("marked serious", alerts[0]["level"], "bad")
    check("telling staff to phone the family", alerts[0]["detail"], "...4567: Meta error 400. Phone the family.")
    check("for this family", alerts[0]["sender_id"], PHONE)
    check("and in the audit log", store.audit_between(None, None, 1)[0]["action"], "send_failed")
    check("Meta's reason is logged", any("template not approved" in str(r.__dict__) for r in caplog.records), True)

    whatsapp.send(PHONE, hello, store)
    check("refused again within the hour: still one alert", len(store.alerts()), 1)

    fake_meta(monkeypatch, error=OSError("network is unreachable"))
    other = "923009998877"
    whatsapp.send(other, hello, store)
    check(
        "Meta out of reach is recorded too",
        store.alerts()[0]["detail"],
        "...8877: could not reach Meta. Phone the family.",
    )

    fake_meta(monkeypatch, error=OSError("network is unreachable"))
    whatsapp.send(PHONE, hello)  # check-ins without a store at hand
    check("with no store to record in, a failed send is only logged", len(store.alerts()), 2)

    class BrokenStore:
        def audit(self, *a, **k):
            raise RuntimeError("database is locked")

    whatsapp.send(PHONE, hello, BrokenStore())  # must not raise: the family's turn carries on
    check("a store that fails while recording does not stop the bot", True, True)


def test_trying_again(check, tmp_path, monkeypatch, caplog):
    """A network that drops some connections to Meta outright: those are tried again."""
    store = SQLiteStore(tmp_path / "retry.db")
    go_live(monkeypatch)
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)
    hello = {"type": "text", "text": {"body": "Hello"}}

    def meta(*answers):
        """Meta's side, giving each answer in turn: an exception to raise, or a body."""
        calls, left = [], list(answers)

        def urlopen(request, timeout=None):
            calls.append(request)
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return FakeResponse(answer)

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        return calls

    refused_connection = urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
    calls = meta(refused_connection, refused_connection, b"{}")
    with caplog.at_level(logging.WARNING, logger="shalamar.whatsapp"):
        whatsapp.send(PHONE, hello, store)
    check("a dropped connection is tried again until it goes through", len(calls), 3)
    check("waiting a little longer each time", waits, [0.5, 1.0])
    check("the same message each time", {c.data for c in calls} == {calls[0].data}, True)
    check("a message that got through raises no alert", store.alerts(), [])
    check(
        "each retry is logged",
        [r.getMessage() for r in caplog.records if r.name == "shalamar.whatsapp"],
        ["could not reach Meta, trying again"] * 2,
    )

    waits.clear()
    calls = meta(*[refused_connection] * 4)
    whatsapp.send(PHONE, hello, store)
    check("four tries in all", (len(calls), waits), (4, [0.5, 1.0, 2.0]))
    check(
        "then the family's number is raised for staff",
        store.alerts()[0]["detail"],
        "...4567: could not reach Meta. Phone the family.",
    )

    waits.clear()
    calls = meta(refused())
    whatsapp.send(PHONE, hello, store)
    check("a message Meta refuses is not sent again", (len(calls), waits), (1, []))

    calls = meta(TimeoutError("timed out"))
    whatsapp.send("923000000002", hello, store)
    check("nor one Meta may have received before the answer timed out", (len(calls), waits), (1, []))

    monkeypatch.setattr(whatsapp, "_MEDIA_IDS", {})
    (tmp_path / "chest.png").write_bytes(b"png")
    meta(refused_connection, b'{"id": "MEDIA-9"}')
    check("a picture upload is tried again too", whatsapp._upload(tmp_path / "chest.png", "chest.png"), "MEDIA-9")


def test_typing_and_template(check, monkeypatch):
    calls = fake_meta(monkeypatch)
    whatsapp.show_typing("wamid.IN")
    check("with no token, no typing indicator is sent", calls, [])

    go_live(monkeypatch)
    whatsapp.show_typing("")
    check("nor for a message without an id", calls, [])
    whatsapp.show_typing("wamid.IN")
    check(
        "live: the parent's message marked read, with typing shown",
        json.loads(calls[0].data),
        {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": "wamid.IN",
            "typing_indicator": {"type": "text"},
        },
    )
    fake_meta(monkeypatch, error=refused(500))
    whatsapp.show_typing("wamid.IN")  # cosmetic: a failure is ignored
    fake_meta(monkeypatch, error=OSError("timed out"))
    whatsapp.show_typing("wamid.IN")
    check("a typing indicator that fails is ignored", True, True)

    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append((to, body)) or True)
    monkeypatch.setattr(whatsapp, "CHECKIN_TEMPLATE", "checkin_v1")
    monkeypatch.setattr(whatsapp, "CHECKIN_TEMPLATE_LANG", "en")
    whatsapp._send_checkin_template(None, PHONE, "Ayesha")
    check(
        "a late check-in goes as the approved template, naming the child",
        sent,
        [
            (
                PHONE,
                {
                    "type": "template",
                    "template": {
                        "name": "checkin_v1",
                        "language": {"code": "en"},
                        "components": [{"type": "body", "parameters": [{"type": "text", "text": "Ayesha"}]}],
                    },
                },
            )
        ],
    )


def test_pictures_upload(check, tmp_path, monkeypatch):
    (tmp_path / "chest.png").write_bytes(b"\x89PNG picture")
    (tmp_path / "notes.txt").write_text("not a picture")
    monkeypatch.setattr(whatsapp, "_MEDIA_IDS", {})
    calls = fake_meta(monkeypatch, body=b'{"id": "MEDIA-7"}')

    check("with no token, no picture is uploaded", whatsapp._upload(tmp_path / "chest.png", "chest.png"), None)
    go_live(monkeypatch)
    check("a file that is not a picture is never uploaded", whatsapp._upload(tmp_path / "notes.txt", "notes.txt"), None)
    check("a missing picture gives no id", whatsapp._upload(tmp_path / "gone.png", "gone.png"), None)
    check("nothing was sent for those", calls, [])

    check(
        "a picture is uploaded and Meta's id returned", whatsapp._upload(tmp_path / "chest.png", "chest.png"), "MEDIA-7"
    )
    check("to the media address", calls[0].full_url, f"https://graph.facebook.com/{whatsapp.GRAPH_VERSION}/555/media")
    check("as a form with the file in it", b"\x89PNG picture" in calls[0].data, True)
    check("named as a PNG", b"Content-Type: image/png" in calls[0].data, True)
    check("the second time it comes from memory", whatsapp._upload(tmp_path / "chest.png", "chest.png"), "MEDIA-7")
    check("without uploading again", len(calls), 1)

    check(
        "a path in the name cannot reach outside the folder",
        whatsapp._upload(media_path("../chest.png", tmp_path), "chest.png"),
        "MEDIA-7",
    )

    monkeypatch.setattr(whatsapp, "_MEDIA_IDS", {})
    fake_meta(monkeypatch, error=refused())
    check("an upload Meta refuses gives no id", whatsapp._upload(tmp_path / "chest.png", "chest.png"), None)
    fake_meta(monkeypatch, body=b"not json")
    check("an answer that is not JSON gives no id", whatsapp._upload(tmp_path / "chest.png", "chest.png"), None)
    fake_meta(monkeypatch, body=b"{}")
    check("an answer with no id gives no id", whatsapp._upload(tmp_path / "chest.png", "chest.png"), None)
    check("and nothing is remembered", whatsapp._MEDIA_IDS, {})


# ---- turning the chatbot's replies into WhatsApp messages -------------------------------------


def test_reply_shapes(check, monkeypatch):
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: "MEDIA-1")
    yes_no = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]

    out = as_messages([Reply("section", "Breathing"), Reply("question", "Is breathing fast?", {"options": yes_no})])
    check("a heading travels in the same message as the question", len(out), 1)
    check("above it", out[0]["interactive"]["body"]["text"], "Breathing\n\nIs breathing fast?")
    check(
        "a question's buttons send their names, not positions",
        [b["reply"]["id"] for b in out[0]["interactive"]["action"]["buttons"]],
        ["yes", "no"],
    )

    long_note = "x" * 1100
    out = as_messages([Reply("note", long_note), Reply("question", "Any fever?", {"options": yes_no})])
    check("text too long for a button message goes first on its own", [m["type"] for m in out], ["text", "interactive"])
    check("and the question keeps only its own words", out[1]["interactive"]["body"]["text"], "Any fever?")

    # Words are never cut (items.py): what does not fit buttons is a list, and what fits neither
    # is numbered text the family answers with a number.
    labels = [{"id": f"k{i}", "label": f"Child {i}"} for i in range(10)]
    out = as_messages([Reply("choice", "Which child?", {"options": labels})])
    rows = out[0]["interactive"]["action"]["sections"][0]["rows"]
    check("a list holds up to ten rows", len(rows), 10)
    labels = [{"id": f"k{i}", "label": f"Child number {i} with a long name"} for i in range(12)]
    out = as_messages([Reply("choice", "Which child?", {"options": labels})])
    check("more than ten, or rows too long: numbered text", out[0]["type"], "text")
    check("every option numbered, whole", "12. Child number 11 with a long name" in out[0]["text"]["body"], True)
    check("and how to answer", out[0]["text"]["body"].endswith("Reply with the number of your answer."), True)

    described = [{"id": "a", "label": "Ayesha", "description": "d" * 20}, {"id": "b", "label": "Bilal"}]
    out = as_messages([Reply("choice", "Which child?", {"options": described})])
    check("options with a description need a list, even when few", out[0]["interactive"]["type"], "list")
    described = [{"id": "a", "label": "Ayesha", "description": "d" * 100}, {"id": "b", "label": "Bilal"}]
    out = as_messages([Reply("choice", "Which child?", {"options": described})])
    check(
        "a description over 72 characters: numbered text, the description kept",
        "1. Ayesha (" + "d" * 100 + ")" in out[0]["text"]["body"],
        True,
    )

    offer = Reply("offer", "See a picture?", {"options": [{"id": "show_picture", "label": "Show me a picture"}]})
    out = as_messages([Reply("section", "Skin"), offer])
    check("an offer of a picture is its own button message", [m["type"] for m in out], ["text", "interactive"])
    offer = Reply("offer", "See a picture?", {"options": [{"id": "show_picture", "label": "Show me a picture please"}]})
    out = as_messages([offer])
    check("a button title over 20 characters goes as a list row instead", out[0]["interactive"]["type"], "list")

    out = as_messages([Reply("note", "Look at this"), Reply("picture", "", {"image": "chest_indrawing.jpg"})])
    check("a picture on its own follows the text before it", [m["type"] for m in out], ["text", "image"])
    out = as_messages([Reply("picture", "")])
    check("a picture with no image named sends nothing", out, [])

    out = as_messages([Reply("understood", "fever: yes"), Reply("note", "Thank you")])
    check(
        "what the chatbot understood is not sent to the family", out, [{"type": "text", "text": {"body": "Thank you"}}]
    )
    check("an empty reply sends nothing", as_messages([Reply("note", "")]), [])

    result = Reply("result", "", {"header": "Home care", "action": "Look after your child at home."})
    out = as_messages([Reply("note", "Done."), result])
    check(
        "a result is a message of its own",
        [m["text"]["body"] for m in out],
        ["Done.", "*Home care*\n\nLook after your child at home."],
    )


def test_result_text(check):
    check(
        "a header the advice already repeats is said once",
        paediatric_items.result_text({"header": "Go to Shalamar now", "action": "Go to Shalamar now, to emergency."}),
        "*Go to Shalamar now*",
    )
    full = paediatric_items.result_text(
        {
            "header": "Home care",
            "action": "Your child can be cared for at home.",
            "cautious": True,
            "home_care": {"heading": "At home", "steps": ["Give fluids", "Keep feeding"]},
            "advice": {"heading": "Come back at once if", "signs": ["not able to drink"]},
            "follow_up": {"lines": ["Return in 3 days."]},
        }
    )
    check(
        "every part, headings in bold",
        full.split("\n"),
        [
            "*Home care*",
            "",
            "Your child can be cared for at home.",
            "",
            "Some questions could not be answered, so this advice is cautious on purpose.",
            "",
            "*At home*",
            "- Give fluids",
            "- Keep feeding",
            "",
            "*Come back at once if*",
            "- not able to drink",
            "",
            "Return in 3 days.",
        ],
    )
    bare = paediatric_items.result_text(
        {"header": "Home care", "action": "Rest.", "home_care": {"heading": "At home", "steps": []}, "advice": {}}
    )
    check("empty sections are left out", bare, "*Home care*\n\nRest.")


def test_shown_in_log(check, caplog):
    with caplog.at_level(logging.INFO, logger="shalamar.whatsapp"):
        whatsapp._show("->", PHONE, {"type": "text", "text": {"body": "One\n\n\nTwo"}})
        whatsapp._show(
            "->",
            PHONE,
            {
                "type": "interactive",
                "interactive": {
                    "body": {"text": "Fever?"},
                    "action": {"buttons": [{"type": "reply", "reply": {"id": "yes", "title": "Yes"}}]},
                },
            },
        )
        whatsapp._show(
            "->",
            PHONE,
            {
                "type": "interactive",
                "interactive": {
                    "body": {"text": "Who?"},
                    "action": {"sections": [{"rows": [{"id": "1", "title": "Ayesha"}]}]},
                },
            },
        )
    lines = [r.getMessage() for r in caplog.records]
    check("text shown with blank lines dropped", lines[0], "-> ...4567: One\nTwo")
    check("buttons shown with their ids", lines[1], "-> ...4567: Fever?\n  [yes] Yes")
    check("list rows shown with their ids", lines[2], "-> ...4567: Who?\n  [1] Ayesha")


# ---- one message from a family, start to finish -----------------------------------------------


def message(text, wamid, sender=PHONE):
    return {"from": sender, "id": wamid, "type": "text", "text": {"body": text}}


def with_a_child(conv, phone=PHONE):
    """The conversation, for a family with one registered child, Sara, who is 2."""
    born = date.today() - timedelta(days=900)
    conv.store.register_child(conv.store.household_for(whatsapp.CHANNEL, phone), "Sara", dob=born.isoformat())
    return conv


def received(conv):
    """What the family sent, as kept for staff."""
    rows = conv.store.db.execute("SELECT text FROM message WHERE sender_id=? AND direction='in'", (PHONE,))
    return [r[0] for r in rows]


def test_handling_a_message(check, tmp_path, monkeypatch, caplog):
    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append((to, body)))

    def bodies():
        return [b["text"]["body"] if b["type"] == "text" else b["interactive"]["body"]["text"] for _, b in sent]

    open_conv = with_a_child(Conversation(Engine(), SQLiteStore(tmp_path / "open.db"), require_enrolment=False))
    whatsapp.handle_message(router_for(open_conv), {"id": "wamid.X", "type": "text", "text": {"body": "hi"}})
    check("a message with no sender is ignored", sent, [])

    whatsapp.handle_message(router_for(open_conv), message("hello", "wamid.1"))
    check(
        "first contact: the opening line, then the first question, in one message",
        bodies(),
        # No language chosen yet (this family skipped sign-up): in English and then Urdu.
        [
            router._say(
                "I work out how urgently your child needs to be seen. I do not diagnose.\n\nIs this about Sara (2 years)?",
                None,
            )
        ],
    )
    check(
        "the first message is kept as the parent's answer, not thrown away",
        open_conv.store.get_conversation(whatsapp.CHANNEL, PHONE) is not None,
        True,
    )

    sent.clear()
    whatsapp.handle_message(router_for(open_conv), message("hello", "wamid.1"))
    check("the same message sent again by Meta is not answered twice", sent, [])

    whatsapp.handle_message(router_for(open_conv), message("yes", "wamid.2"))
    check("the next message continues the conversation", len(sent), 1)
    check("without the opening line again", "I do not diagnose" in bodies()[0], False)

    sent.clear()
    voice = {"from": PHONE, "id": "wamid.3", "type": "audio", "audio": {"id": "media-9"}}
    whatsapp.handle_message(router_for(open_conv), voice)
    # In the middle of a check: the 1122 line, then "please answer this question" with the
    # question that was waiting sent again under it.
    check(
        "a voice note mid-check: what the chatbot can read, and the question again",
        bodies()[0].startswith(conversation.UNSUPPORTED_URGENT) and conversation.UNREADABLE_MID_CHECK in bodies()[0],
        True,
    )
    check("and staff can see one was sent", "(sent a voice note)" in received(open_conv), True)

    sent.clear()
    whatsapp.handle_message(router_for(open_conv), voice | {"id": "wamid.3b"})
    check(
        "a second voice note in the same check: without the 1122 line again",
        (conversation.UNSUPPORTED_URGENT in bodies()[0], conversation.UNREADABLE_MID_CHECK in bodies()[0]),
        (False, True),
    )

    sent.clear()
    whatsapp.handle_message(
        router_for(open_conv), {"from": PHONE, "id": "wamid.3r", "type": "reaction", "reaction": {"emoji": "👍"}}
    )
    check("a 👍 on one of the chatbot's messages gets no reply", sent, [])

    stopped = with_a_child(Conversation(Engine(), SQLiteStore(tmp_path / "stopped.db"), require_enrolment=False))
    whatsapp.handle_message(router_for(stopped), message("my baby has a cough", "wamid.s1"))
    stopped.store.hold(stopped.store.household_for(whatsapp.CHANNEL, PHONE), "paediatrics", by="Dr. Sara")
    stopped.store.record_notice(
        "family", stopped.stopped(whatsapp.CHANNEL, PHONE)["at"], whatsapp.CHANNEL, PHONE, "paediatrics"
    )
    sent.clear()
    whatsapp.handle_message(
        router_for(stopped), {"from": PHONE, "id": "wamid.s2", "type": "image", "image": {"id": "m"}}
    )
    check(
        "a photo from a family staff have stopped gets only the not-available notice",
        [body["text"]["body"] for _, body in sent],
        [router._say(stopped.engine.rules["availability"]["stopped"], None)],  # no language chosen: both
    )
    check(
        "it is kept for staff, like their other messages",
        "(sent a photo)" in received(stopped),
        True,
    )

    sent.clear()
    closed = Conversation(Engine(), SQLiteStore(tmp_path / "closed.db"), require_enrolment=True)
    whatsapp.handle_message(router_for(closed), message("my baby has a cough", "wamid.4", sender="923007776655"))
    check("a number not registered gets one reply", len(sent), 1)
    check("which does not introduce a service it cannot use", "I do not diagnose" in bodies()[0], False)
    check("and gives Shalamar's number instead", "042-111-205-205" in bodies()[0], True)

    sent.clear()
    monkeypatch.setattr(whatsapp, "VERBOSE", True)
    with caplog.at_level(logging.INFO, logger="shalamar.whatsapp"):
        whatsapp.handle_message(router_for(open_conv), message("3 years", "wamid.5"))
    check(
        "with messages shown, the parent's words are logged",
        any(r.getMessage() == "<- ...4567: 3 years" for r in caplog.records),
        True,
    )

    check("each family has its own lock", whatsapp._family_lock("1") is whatsapp._family_lock("2"), False)
    check("the same family always gets the same one", whatsapp._family_lock("1") is whatsapp._family_lock("1"), True)


def test_process(check, tmp_path, monkeypatch, caplog):
    handled = []
    monkeypatch.setattr(whatsapp, "handle_message", lambda conv, m: handled.append(m["id"]))

    whatsapp.process(None, b"not json")
    whatsapp.process(None, b"")
    check("a body that is not JSON is dropped", handled, [])

    with caplog.at_level(logging.DEBUG, logger="shalamar.whatsapp"):
        whatsapp.process(None, json.dumps(STATUS).encode())
        whatsapp.process(None, b'{"entry": []}')
    check("a delivery receipt is not handled as a message", handled, [])
    contained = [getattr(r, "contained", None) for r in caplog.records if r.getMessage() == "callback with no message"]
    check("the log says what came instead", contained, ["messaging_product, metadata, statuses", "nothing recognised"])

    two = envelope(message("first", "wamid.A"))
    two["entry"][0]["changes"][0]["value"]["messages"].append(message("second", "wamid.B"))
    whatsapp.process(None, json.dumps(two).encode())
    check("every message in a callback is handled, in order", handled, ["wamid.A", "wamid.B"])

    def broken(conv, m):
        handled.append(m["id"])
        raise RuntimeError("the model crashed")

    monkeypatch.setattr(whatsapp, "handle_message", broken)
    handled.clear()
    with caplog.at_level(logging.ERROR, logger="shalamar.whatsapp"):
        whatsapp.process(None, json.dumps(two).encode())
    check("one message failing does not lose the next", handled, ["wamid.A", "wamid.B"])
    check("each failure is logged", sum(r.getMessage() == "a message could not be handled" for r in caplog.records), 2)


# ---- the background senders --------------------------------------------------------------------


class Stop(Exception):
    """Ends a loop that otherwise runs for the life of the service."""


def stop_after(monkeypatch, rounds=1):
    """time.sleep that lets `rounds` rounds of a loop run, then stops it."""
    left = [rounds]

    def sleep(seconds):
        left[0] -= 1
        if left[0] <= 0:
            raise Stop

    monkeypatch.setattr(time, "sleep", sleep)


def test_outbox(check, tmp_path, monkeypatch, caplog):
    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append((to, body["text"]["body"])))
    conv = Conversation(Engine(), SQLiteStore(tmp_path / "outbox.db"), require_enrolment=False)
    conv.store.queue_out(whatsapp.CHANNEL, PHONE, "Dr. Ali will call you at 4 pm.")
    conv.store.queue_out("other", PHONE, "For another channel, not WhatsApp.")

    stop_after(monkeypatch, rounds=2)
    with contextlib.suppress(Stop):
        whatsapp.deliver_outbox(conv.store.platform)
    check("a staff message is sent to the family, once", sent, [(PHONE, "Dr. Ali will call you at 4 pm.")])

    conv.store.queue_out(whatsapp.CHANNEL, PHONE, "Again")
    monkeypatch.setattr(
        conv.store.platform, "outbox_waiting", lambda channel: (_ for _ in ()).throw(RuntimeError("locked"))
    )
    stop_after(monkeypatch, rounds=1)
    with caplog.at_level(logging.ERROR, logger="shalamar.whatsapp"), contextlib.suppress(Stop):
        whatsapp.deliver_outbox(conv.store.platform)
    check(
        "a failure is logged and the loop carries on",
        [r.getMessage() for r in caplog.records if r.name == "shalamar.whatsapp"],
        ["staff messages could not be read"],
    )


def test_checkin_loop(check, tmp_path, monkeypatch, caplog):
    """The paediatric chatbot's scheduled round (its check-ins and quiet-family alerts) and its medicine
    reminders, run by the platform for WhatsApp, sending through the router."""
    from shalamar import medicine, router
    from shalamar_paediatrics.follow_up import checkins

    sent = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append((to, body["type"])))
    conv = Conversation(Engine(), SQLiteStore(tmp_path / "checkins.db"), require_enrolment=False)
    given = {}

    def due(store, conv_, channel, deliver, *, now=None, template=None, lock=None):
        given["channel"], given["template"] = channel, template
        deliver(PHONE, lambda: [Reply("question", "Is Ayesha better?")])
        if template:
            template("923000000001", "Ayesha")
        return ["check-in sent"]

    monkeypatch.setattr(checkins, "run_due", due)
    monkeypatch.setattr(medicine, "run_due", lambda *a, **k: ["medicine reminder sent"])
    monkeypatch.setattr(whatsapp, "CHECKIN_TEMPLATE", "")

    def one_round():
        threads = []
        real = router.threading.Thread
        monkeypatch.setattr(router.threading, "Thread", lambda **kw: threads.append(real(**kw)) or threads[-1])
        # A new router each round: it reads the template setting as it is made.
        built = whatsapp.make_router(conv.store.platform, [paediatric_loaded(conv)], require_enrolment=False)
        ended = threading.Barrier(2, action=built.stopping.set)  # one round each, then stop
        built.stopping.wait = lambda seconds: ended.wait(timeout=10)
        built.run_rounds()
        for t in threads:
            t.join(timeout=10)
        monkeypatch.setattr(router.threading, "Thread", real)

    with caplog.at_level(logging.INFO, logger="shalamar.router"):
        one_round()
    check("check-ins are run for WhatsApp", given["channel"], "whatsapp")
    check("with no template set, none is offered", given["template"], None)
    check("a due check-in is sent to the family", sent, [(PHONE, "text")])
    check(
        "what was sent is logged",
        sorted(r.detail for r in caplog.records if r.getMessage() == "scheduled"),
        ["check-in sent", "medicine reminder sent"],
    )

    sent.clear()
    monkeypatch.setattr(whatsapp, "CHECKIN_TEMPLATE", "checkin_v1")
    one_round()
    check("with a template set, a late check-in uses it", sent, [(PHONE, "text"), ("923000000001", "template")])

    monkeypatch.setattr(checkins, "run_due", lambda *a, **k: 1 / 0)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="shalamar.router"):
        one_round()
    check(
        "a failure is logged and the loop carries on",
        [r.getMessage() for r in caplog.records if r.name == "shalamar.router"],
        ["a chatbot's scheduled round failed"],
    )


def test_main(check, tmp_path, monkeypatch):
    import uvicorn

    from shalamar import logs

    started, served = [], {}

    class Thread:
        def __init__(self, target, args, daemon, name=""):
            self.target, self.daemon, self.name = target, daemon, name

        def start(self):
            started.append((self.name or self.target.__name__, self.daemon))

    from shalamar import router

    monkeypatch.setattr(logs, "setup", lambda name: served.setdefault("logs", name))
    monkeypatch.setattr(whatsapp.threading, "Thread", Thread)
    monkeypatch.setattr(router.threading, "Thread", Thread)
    monkeypatch.setattr(whatsapp, "PlatformStore", lambda: PlatformStore(tmp_path / "main.db"))
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.update(app=app, **kw))

    whatsapp.main()
    check("logs as the WhatsApp service", served["logs"], "whatsapp")
    check(
        "the staff messages and each chatbot's round (check-ins) run in the background",
        started,
        [("deliver_outbox", True), ("due-paediatrics", True), ("reminders-paediatrics", True)],
    )
    check(
        "the webhook is served on the configured address",
        (served["host"], served["port"]),
        (whatsapp.HOST, whatsapp.PORT),
    )
    check(
        "with the router it made, on the platform's store", isinstance(served["app"].state.store, PlatformStore), True
    )
