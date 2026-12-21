"""The shared number: the menu, and which chatbot each message goes to.

uv run pytest tests/features/test_router.py
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from helpers import e

from shalamar import registration, router, whatsapp
from shalamar.conversation import Conversation
from shalamar.store import SQLiteStore

PHONE = "923000007801"
STAFF = {"name": "Nurse Test", "username": "nurse"}


class FakeBot:
    """A stand-in diabetes chatbot: says what it was given, and finishes when told to."""

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.done = False

    def handle(self, patient, text=None, *, message_id=None):
        self.seen.append(text or "")
        return [router_item(f"diabetes heard: {text}")]

    def open(self, patient):
        self.seen.append("(opened)")
        return [router_item("diabetes: first question")]

    def finished(self, patient):
        return self.done


def router_item(text):
    from diabetes_bot import Outgoing

    return Outgoing("text", text)


class Phone:
    """One family's WhatsApp, through the router, with every message it would receive."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bot=None, enrol=True) -> None:
        self.store = SQLiteStore(tmp_path / "r.db")
        self.conv = Conversation(e, self.store, require_enrolment=True)
        self.bot = bot or FakeBot()
        self.got: list[dict] = []
        self.clock = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
        self.n = 0
        monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: self.got.append(body) or True)
        self.router = router.Router(
            self.conv,
            {router.DIABETES: self.bot},
            channel=whatsapp.CHANNEL,
            paediatrics=lambda m: whatsapp._paediatrics(self.conv, m),
            paediatric_replies=lambda s, r: whatsapp._send_replies(self.conv, s, r),
            send=lambda to, body: self.got.append(body),
            upload=lambda path: "MEDIA",
            now=lambda: self.clock,
        )
        if enrol:
            code = registration.register(self.store, STAFF, PHONE, "", [{"name": "Zara", "dob": "2024-01-01"}])
            for text in (code["codes"][0]["code"], "English", "I agree"):
                self.conv.handle(whatsapp.CHANNEL, PHONE, text)

    def say(self, text: str, tap: str | None = None) -> list[str]:
        """What the family reads after sending `text` (or tapping the button `tap`)."""
        self.n += 1
        if tap:
            message = {"from": PHONE, "id": f"w{self.n}", "type": "interactive",
                       "interactive": {"type": "button_reply", "button_reply": {"id": tap, "title": text}}}  # fmt: skip
        else:
            message = {"from": PHONE, "id": f"w{self.n}", "type": "text", "text": {"body": text}}
        start = len(self.got)
        self.router.handle(message, whatsapp.text_of(message))
        return [self._words(b) for b in self.got[start:]]

    @staticmethod
    def _words(body: dict) -> str:
        if body["type"] == "text":
            return body["text"]["body"]
        if body["type"] == "interactive":
            return body["interactive"]["body"]["text"]
        return f"({body['type']})"

    def menu_buttons(self) -> list[str]:
        last = next(b for b in reversed(self.got) if b["type"] == "interactive")
        return [b["reply"]["id"] for b in last["interactive"]["action"]["buttons"]]


def menu_shown(words: list[str]) -> bool:
    return any(w.startswith(router.MENU) for w in words)


def test_a_ready_family_with_no_chatbot_yet_gets_the_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    words = phone.say("hello")
    check("the menu", menu_shown(words), True)
    check("both chatbots offered, to everyone", phone.menu_buttons(), ["menu:paediatrics", "menu:diabetes"])
    check(
        "numbered too, with how to come back", ("1. Child's illness" in words[0], router.BACK in words[0]), (True, True)
    )
    check("no emergency line before it (the hospital's decision)", "1122" in words[0], False)


def test_picking_a_programme_the_number_is_not_registered_for(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.say("hi")
    words = phone.say("2")
    check("told where to register", words, [router.REGISTER[router.DIABETES]])
    check("the chatbot is not opened", phone.bot.seen, [])
    check("staff can see it", phone.store.route(PHONE)["menu_open"], 1)
    acts = [r["action"] for r in phone.store.db.execute("SELECT action FROM audit").fetchall()]
    check("in the audit log", "programme_not_registered" in acts, True)


def test_pick_by_number_or_button_then_messages_stay_with_that_chatbot(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", "diabetes"})
    phone.say("hi")
    check("a tap opens it", phone.say("Diabetes", tap="menu:diabetes"), ["diabetes: first question"])
    check("then '1' is an answer to that chatbot, not a menu choice", phone.say("1"), ["diabetes heard: 1"])
    check("and so is anything else", phone.say("yes"), ["diabetes heard: yes"])


def test_menu_at_any_time_and_picking_again_carries_on(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", "diabetes"})
    phone.say("hi")
    phone.say("2")
    phone.say("1")
    for word in ("menu", "MENU", "مینو"):
        check(f"{word!r} brings the menu back mid-check", menu_shown(phone.say(word)), True)
    phone.say("2")
    check("picking it again carries on (the chatbot is reopened, not restarted)", phone.bot.seen[-1], "(opened)")
    check("'menu' inside a sentence is an answer", menu_shown(phone.say("show me the menu please")), False)


def test_child_illness_starts_or_resumes_the_paediatric_check(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.say("hi")
    asked = phone.say("1")
    check("the paediatric check starts", any("Zara" in w for w in asked), True)
    check("its answers go to it", phone.store.route(PHONE)["bot"], "paediatrics")
    phone.say("Yes")  # is this about Zara?
    question = phone.say("she has a cough")[-1]
    phone.say("menu")
    check("picked again: the same question, asked again", phone.say("1")[-1], question)


def test_after_24_quiet_hours_the_menu_comes_back(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", "diabetes"})
    phone.say("hi")
    phone.say("2")
    phone.clock += timedelta(hours=23)
    check("within 24 hours: still that chatbot", phone.say("yes"), ["diabetes heard: yes"])
    phone.clock += timedelta(hours=24, minutes=1)
    check("after 24 quiet hours: the menu", menu_shown(phone.say("hello again")), True)


def test_after_an_outcome_the_next_message_gets_the_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", "diabetes"})
    phone.say("hi")
    phone.say("2")
    phone.bot.done = True
    phone.say("last answer")
    check("the check is over: the menu", menu_shown(phone.say("my sugar is high again")), True)


def test_a_paediatric_outcome_still_takes_thanks_and_a_reply_it_waits_for(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.say("hi")
    phone.say("1")
    phone.store.save_conversation(whatsapp.CHANNEL, PHONE, stage="done")
    phone.store.save_route(PHONE, bot="paediatrics", menu_open=False, finished=True, at=phone.clock.isoformat())
    check("'thanks' after an outcome: the paediatric chatbot answers", menu_shown(phone.say("thanks")), False)
    check("anything else: the menu", menu_shown(phone.say("my child has a fever now")), True)
    phone.store.save_conversation(whatsapp.CHANNEL, PHONE, stage="checkin")
    check("a check-in it is waiting on skips the menu", menu_shown(phone.say("better")), False)


def test_numbers_not_registered_get_the_usual_reply_and_no_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, enrol=False)
    words = phone.say("hello")
    check("no menu", menu_shown(words), False)
    check("the usual answer for an unregistered number", bool(words), True)


def test_the_same_message_twice_is_handled_once(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_programmes(PHONE, {"paediatrics", "diabetes"})
    monkeypatch.setattr(whatsapp, "ROUTER", phone.router)
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    for text in ("hi", "2"):
        message = {"from": PHONE, "id": f"dup-{text}", "type": "text", "text": {"body": text}}
        whatsapp.handle_message(phone.conv, message)
        whatsapp.handle_message(phone.conv, message)  # Meta sent it again
    check("opened once", phone.bot.seen, ["(opened)"])


def test_the_real_diabetes_chatbot_behind_the_menu(check, tmp_path, monkeypatch):
    from diabetes_bot import DiabetesBot

    phone = Phone(tmp_path, monkeypatch, bot=DiabetesBot(tmp_path / "bots", voice=False))
    phone.store.set_programmes(PHONE, {"diabetes"})
    phone.say("hi")
    words = phone.say("2")
    check("its greeting and first question", any("Shalamar Diabetes Helper" in w for w in words), True)
    check("a paediatric pick is refused for a diabetes-only number", phone.say("menu") and phone.say("1"),
          [router.REGISTER[router.PAEDIATRICS]])  # fmt: skip


def test_bots_publish_no_web_pages(check, tmp_path):
    """The platform serves every page; a chatbot's own web server is never started."""
    import sys

    from diabetes_bot import DiabetesBot  # noqa: F401

    check("the diabetes chatbot's web server is not loaded", "triage_bot.app.api" in sys.modules, False)
    app = whatsapp.create_app(Conversation(e, SQLiteStore(tmp_path / "w.db")))
    paths = {getattr(r, "path", "") for r in app.routes}
    check("the webhook serves only Meta's callback and /health", paths <= {"", "/{path:path}", "/health"}, True)


def test_an_urdu_family_gets_the_menu_in_urdu_with_its_voice_note(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_family_language(PHONE, "ur")
    start = len(phone.got)
    words = phone.say("salam")
    kinds = [b["type"] for b in phone.got[start:]]
    check("the voice note, then the menu", kinds, ["audio", "interactive"])
    check("in Urdu", words[-1].startswith("شالامار ہسپتال"), True)
    check("Urdu buttons", [b["reply"]["title"] for b in phone.got[-1]["interactive"]["action"]["buttons"]],
          ["بچے کی بیماری", "شوگر (ذیابیطس)"])  # fmt: skip
    phone.store.set_family_read_aloud(PHONE, False)
    phone.say("menu")
    check("no voice note for a family that wrote 'voice off'", phone.got[-2]["type"] != "audio", True)
