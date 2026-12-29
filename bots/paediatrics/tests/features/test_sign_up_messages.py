"""What a family is told while signing up, message for message, as it was before sign-up moved
into the platform (src/shalamar/signup.py), except these agreed changes:

- a number that is not registered is told "If you or your child are unwell..." (was "If your child");
- a registered number whose code has not been accepted gets only "Please send your Shalamar code",
  whatever it sends: an emergency, a voice note, or anything while the chatbot is paused (before,
  an emergency was answered, a voice note got the "1122" line, and a pause its notice). A number
  staff switched off likewise gets only the not-registered lines, an emergency included.
- before a family has chosen a language, each message whose Urdu is all agreed goes in English
  and then Urdu (23 Dec 2026): the not-registered lines, "Too many tries" and the chatbot-paused
  notice;
- the language question opens with the chatbot's welcome the first time (28 Dec 2026);
- Punjabi is a third language, and "Would you like the questions read out loud?" is asked once after the
  language (28 Dec 2026): "yes" in the scenes. Results end "always come to Shalamar".
- the messages sent before a language is chosen have Punjabi too, after the Urdu (29 Dec 2026).

tests/data/sign_up_messages.json holds the messages, recorded from the paediatric chatbot as it was
(9857362) and those changes. Every scene goes through the real WhatsApp path.

    uv run pytest tests/features/test_sign_up_messages.py
"""

import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest
from helpers import router_for

from shalamar import whatsapp
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

RECORDED = json.loads((Path(__file__).resolve().parents[1] / "data" / "sign_up_messages.json").read_text())

STAFF = {"name": "Nurse Test", "username": "nurse"}
got: list = []
n = [0]


def words(body):
    t = body["type"]
    if t == "text":
        return ["text", body["text"]["body"]]
    if t == "interactive":
        i = body["interactive"]
        opts = [b["reply"]["title"] for b in i["action"].get("buttons", [])] or [
            r["title"] for s in i["action"].get("sections", []) for r in s["rows"]
        ]
        return ["interactive", i["body"]["text"], opts]
    return [t]


def tap(conv, phone, button_id, title):
    n[0] += 1
    start = len(got)
    msg = {
        "from": phone,
        "id": f"w{n[0]}",
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": button_id, "title": title}},
    }
    whatsapp.handle_message(router_for(conv), msg)
    return [words(b) for _, b in got[start:]]


def say(conv, phone, text):
    if text.startswith("<tap:"):
        bid, title = text[5:-1].split("|")
        return tap(conv, phone, bid, title)
    n[0] += 1
    start = len(got)
    msg = {"from": phone, "id": f"w{n[0]}", "type": "text", "text": {"body": text}}
    if text == "<voice>":
        msg = {"from": phone, "id": f"w{n[0]}", "type": "audio", "audio": {"id": "x"}}
    whatsapp.handle_message(router_for(conv), msg)
    return [words(b) for _, b in got[start:]]


def fresh():
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "t.db")
    return Conversation(Engine(), store, require_enrolment=True)


def family(conv, phone, kids):
    return registration.register(
        conv.store,
        STAFF,
        phone,
        "",
        [{"name": k, "dob": (date.today() - timedelta(days=900)).isoformat()} for k in kids],
    )


P = "923001110001"
codes = {}


def reg(kids, key="c"):
    def go(conv):
        r = family(conv, P, kids)
        codes[key] = [c["code"] for c in r["codes"]]

    return go


class C:
    def __init__(self, i, key="c"):
        self.i, self.key = i, key

    def __str__(self):
        return codes[self.key][self.i]


def run(steps):
    conv = fresh()
    said = []
    for s in steps:
        if callable(s):
            s(conv)
            continue
        phone, text = s
        if isinstance(text, C):
            text = str(text)
        elif isinstance(text, list):
            text = " ".join(str(t) for t in text)
        said.append(say(conv, phone, text))
    return said


def pause(conv):
    conv.store.pause(by="test", reason="maintenance")


def unpause(conv):
    conv.store.end_pause()


def switch_off(conv):
    conv.store.set_enabled(P, False)


SCENES = {
    "unregistered": [(P, "hello"), (P, "my child is not breathing"), (P, "123456")],
    "one child, English": [
        reg(["Sara"]),
        (P, "hi"),
        (P, C(0)),
        (P, "English"),
        (P, "yes"),
        (P, "I agree"),
        (P, "Yes"),
        (P, "yes"),
        (P, "she has a cough"),
    ],
    "one child, Urdu": [reg(["Sara"]), (P, C(0)), (P, "Urdu"), (P, "yes"), (P, "I agree"), (P, "Yes"), (P, "yes")],
    "two codes at once": [reg(["Sara", "Ali"]), (P, [C(0), C(1)]), (P, "English"), (P, "yes"), (P, "I agree")],
    "one right one wrong": [reg(["Sara", "Ali"]), (P, [C(0), "000000"]), (P, "English"), (P, "yes"), (P, "I agree")],
    "wrong codes and lockout": [
        reg(["Sara"]),
        (P, "000000"),
        (P, "111111"),
        (P, "222222"),
        (P, "333333"),
        (P, "444444"),
        (P, C(0)),
    ],
    "digits not a code": [reg(["Sara"]), (P, "4444"), (P, "3838h")],
    "emergency before code": [reg(["Sara"]), (P, "my child is not breathing")],
    "emergency after code, before language": [reg(["Sara"]), (P, C(0)), (P, "my child is not breathing")],
    "emergency at consent": [reg(["Sara"]), (P, C(0)), (P, "English"), (P, "yes"), (P, "she is having a fit")],
    "decline then change mind": [
        reg(["Sara"]),
        (P, C(0)),
        (P, "English"),
        (P, "yes"),
        (P, "I don't agree"),
        (P, "hello"),
        (P, "I agree"),
        (P, "Yes"),
    ],
    "language retry and switch at consent": [
        reg(["Sara"]),
        (P, C(0)),
        (P, "French"),
        (P, "English"),
        (P, "yes"),
        (P, "urdu"),
        (P, "1"),
    ],
    "second child's code later": [
        reg(["Sara", "Ali"]),
        (P, C(0)),
        (P, "English"),
        (P, "yes"),
        (P, "I agree"),
        (P, "Yes"),
        (P, "yes"),
        (P, "cough"),
        (P, C(1)),
        (P, "Switch now"),
    ],
    "taps at language and consent": [
        reg(["Sara"]),
        (P, C(0)),
        (P, "<tap:ur|Urdu – اردو>"),
        (P, "ہاں"),
        (P, "<tap:agree|متفق ہوں>"),
        (P, "Yes"),
    ],
    "paused during sign-up": [reg(["Sara"]), (P, C(0)), pause, (P, "English"), (P, "my child is not breathing")],
    "paused before code": [reg(["Sara"]), pause, (P, "hello"), (P, C(0))],
    "switched off, then an emergency": [
        reg(["Sara"]),
        (P, C(0)),
        (P, "English"),
        (P, "yes"),
        (P, "I agree"),
        (P, "Yes"),
        switch_off,
        (P, "my child is not breathing"),
    ],
    "hi before code": [reg(["Sara"]), (P, "hi"), (P, "hello")],
    "voice note before code": [reg(["Sara"]), (P, "<voice>")],
    "voice notes during sign-up": [
        reg(["Sara"]),
        (P, C(0)),
        (P, "<voice>"),
        (P, "<voice>"),
        (P, "English"),
        (P, "yes"),
        (P, "<voice>"),
        (P, "<voice>"),
        (P, "I agree"),
        (P, "Yes"),
    ],
    "unregistered voice note": [(P, "<voice>")],
}


@pytest.fixture(autouse=True)
def phone_line(monkeypatch):
    """WhatsApp as the family's phone: what is sent is kept, nothing goes to Meta."""
    got.clear()
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: got.append((to, body)) or True)
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: None)  # as recorded: no pictures or voice notes
    monkeypatch.setattr(whatsapp, "ROUTER", None)


@pytest.mark.parametrize("scene", list(SCENES))
def test_a_family_is_told_what_it_was_told(check, scene):
    want = [replies for _, replies in RECORDED[scene]]
    check(scene, run(SCENES[scene]), want)


def test_every_recorded_scene_is_played(check):
    check("the same scenes", sorted(SCENES), sorted(RECORDED))
