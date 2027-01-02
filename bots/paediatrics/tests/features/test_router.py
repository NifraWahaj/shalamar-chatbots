"""The shared number: the menu, and which chatbot each message goes to.

uv run pytest tests/features/test_router.py

No other chatbot is plugged in today, so the menu is tested with a stand-in second chatbot
("sample", with a description of its own). With one chatbot there is no menu.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from helpers import Chat, born, e, registered_for, router_for

from shalamar import router, whatsapp
from shalamar.plug import Description
from shalamar_paediatrics.bot import PaediatricBot
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.description import DESCRIPTION as PAEDIATRIC
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000007801"
STAFF = {"name": "Nurse Test", "username": "nurse"}
SAMPLE = "sample"


SAMPLE_DESCRIPTION = Description(
    programme=SAMPLE,
    name="Sample",
    menu_line="Sample chatbot",
    button="Sample",
    pick_words=frozenset({"sample"}),
    register_line="Please register for the sample chatbot first.",
    case_prefix="S",
    consent="The sample study. Do you agree?",
    consent_agree="I agree",
    consent_decline="I don't agree",
    consent_thanks="Thank you.",
    consent_declined="No problem.",
    time_limit=2,
)


@dataclass(frozen=True)
class Item:
    kind: str
    text: str = ""
    file: Path | None = None


class FakeBot:
    """A stand-in second chatbot: says what it was given, and finishes when told to."""

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.done = False

    def handle(self, patient, text=None, *, message_id=None):
        self.seen.append(text or "")
        return [Item("text", f"sample heard: {text}")]

    def open(self, patient):
        self.seen.append("(opened)")
        return [Item("text", "sample: first question")]

    def finished(self, patient):
        return self.done


class Phone:
    """One family's WhatsApp, through the router, with every message it would receive."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bot=None, enrol=True, bots=None) -> None:
        self.store = SQLiteStore(tmp_path / "r.db")
        self.conv = Conversation(e, self.store, require_enrolment=True)
        self.bot = bot or FakeBot()
        self.got: list[dict] = []
        self.clock = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
        self.n = 0
        monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: self.got.append(body) or True)
        paediatric = (PAEDIATRIC, PaediatricBot(self.conv, whatsapp.CHANNEL))
        self.router = router.Router(
            self.store,
            [paediatric, *([(SAMPLE_DESCRIPTION, self.bot)] if bots is None else bots)],
            channel=whatsapp.CHANNEL,
            require_enrolment=True,
            send=lambda to, body: self.got.append(body),
            upload=lambda path: "MEDIA",
            now=lambda: self.clock,
        )
        if enrol:
            code = registration.register(self.store, STAFF, PHONE, "", [{"name": "Zara", "dob": born(36)}])
            signing = Chat(self.conv)  # the platform's sign-up, without the router (no route yet)
            for text in (code["codes"][0]["code"], "English", "I agree", "Yes"):
                signing.handle(whatsapp.CHANNEL, PHONE, text)

    def say(self, text: str, tap: str | None = None, row: str | None = None) -> list[str]:
        """What the family reads after sending `text` (or tapping the button `tap`, or the list row
        `row`)."""
        self.n += 1
        if tap:
            message = {"from": PHONE, "id": f"w{self.n}", "type": "interactive",
                       "interactive": {"type": "button_reply", "button_reply": {"id": tap, "title": text}}}  # fmt: skip
        elif row:
            message = {"from": PHONE, "id": f"w{self.n}", "type": "interactive",
                       "interactive": {"type": "list_reply", "list_reply": {"id": row, "title": text}}}  # fmt: skip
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

    def menu_rows(self) -> list[str]:
        last = next(b for b in reversed(self.got) if b["type"] == "interactive")
        assert last["interactive"]["type"] == "list", "the menu was sent with buttons, not a list"
        return [r["id"] for r in last["interactive"]["action"]["sections"][0]["rows"]]

    def menu_buttons(self) -> list[str]:
        last = next(b for b in reversed(self.got) if b["type"] == "interactive")
        return [b["reply"]["id"] for b in last["interactive"]["action"]["buttons"]]


def menu_shown(words: list[str]) -> bool:
    return any(w.startswith(router.MENU) for w in words)


def test_a_ready_family_with_no_chatbot_yet_gets_the_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    words = phone.say("hello")
    check("the menu", menu_shown(words), True)
    check("both chatbots offered, to everyone", phone.menu_buttons(), ["menu:paediatrics", f"menu:{SAMPLE}"])
    check(
        "numbered too, with how to come back",
        ("1. Paediatrics" in words[-1], router.BACK in words[-1]),
        (True, True),
    )
    check("no emergency line before it (the hospital's decision)", "1122" in words[0], False)


def test_picking_a_programme_the_number_is_not_registered_for(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    phone.say("hi")
    words = phone.say("2")
    check("told where to register", words, [SAMPLE_DESCRIPTION.register_line])
    check("the chatbot is not opened", phone.bot.seen, [])
    check("staff can see it", phone.store.route(PHONE)["menu_open"], 1)
    acts = [r["action"] for r in phone.store.db.execute("SELECT action FROM audit").fetchall()]
    check("in the audit log", "programme_not_registered" in acts, True)


def test_pick_by_number_or_button_then_messages_stay_with_that_chatbot(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    check("a tap opens it", phone.say("Sample", tap=f"menu:{SAMPLE}"), ["sample: first question"])
    check("then '1' is an answer to that chatbot, not a menu choice", phone.say("1"), ["sample heard: 1"])
    check("and so is anything else", phone.say("yes"), ["sample heard: yes"])


def test_menu_at_any_time_and_picking_again_carries_on(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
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
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")
    phone.clock += timedelta(hours=23)
    check("within 24 hours: still that chatbot", phone.say("yes"), ["sample heard: yes"])
    phone.clock += timedelta(hours=24, minutes=1)
    check("after 24 quiet hours: the menu", menu_shown(phone.say("hello again")), True)


def test_after_an_outcome_the_next_message_gets_the_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")
    phone.bot.done = True
    phone.say("last answer")
    check("the check is over: the menu", menu_shown(phone.say("something new")), True)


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
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    monkeypatch.setattr(whatsapp, "ROUTER", phone.router)
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    for text in ("hi", "2"):
        message = {"from": PHONE, "id": f"dup-{text}", "type": "text", "text": {"body": text}}
        whatsapp.handle_message(phone.router, message)
        whatsapp.handle_message(phone.router, message)  # Meta sent it again
    check("opened once", phone.bot.seen, ["(opened)"])


def test_bots_publish_no_web_pages(check, tmp_path):
    """The platform serves every page."""
    app = whatsapp.create_app(router_for(Conversation(e, SQLiteStore(tmp_path / "w.db"))))
    paths = {getattr(r, "path", "") for r in app.routes}
    check("the webhook serves only Meta's callback and /health", paths <= {"", "/{path:path}", "/health"}, True)


def test_an_urdu_family_gets_the_menu_in_urdu_with_its_voice_note(check, tmp_path, monkeypatch):
    # The menu's recording is made for the chatbots plugged in (tools/make_audio.py: voice.menu);
    # a stand-in here, as none is plugged in beside the paediatric one.
    monkeypatch.setattr(router.voice, "recording", lambda key, lang: "audio/ur-female/voice.menu.ogg")
    phone = Phone(tmp_path, monkeypatch)
    phone.store.set_family_language(PHONE, "ur")
    start = len(phone.got)
    words = phone.say("salam")
    kinds = [b["type"] for b in phone.got[start:]]
    check("the voice note, then the menu", kinds, ["audio", "interactive"])
    check("in Urdu", words[-1].startswith("آپ کو کس چیز میں مدد چاہیے؟"), True)
    check("Urdu buttons, English where its Urdu is not agreed",
          [b["reply"]["title"] for b in phone.got[-1]["interactive"]["action"]["buttons"]],
          ["پیڈیاٹرکس", "Sample"])  # fmt: skip
    phone.store.set_family_read_aloud(PHONE, False)
    phone.say("menu")
    check("no voice note for a family that wrote 'voice off'", phone.got[-2]["type"] != "audio", True)


# ---- one chatbot: no menu -----------------------------------------------------------------------

SCRIPT = ["hello", "Yes", "she has a cough", "2", "no", "menu", "1", "not sure", "thanks", "my child has a fever now"]


def test_with_one_chatbot_there_is_no_menu(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bots=[])
    said = [w for text in SCRIPT for w in phone.say(text)]
    check("the menu is never sent", menu_shown(said), False)
    check("every message went to the one chatbot", phone.store.route(PHONE)["bot"], "paediatrics")
    acts = {r["action"] for r in phone.store.db.execute("SELECT action FROM audit").fetchall()}
    check("no menu in the audit log", acts & {"menu_shown", "menu_choice", "programme_not_registered"}, set())


def test_with_one_chatbot_a_family_gets_what_they_got_before_the_menu(check, tmp_path, monkeypatch):
    """The same chat through the router with only the paediatric chatbot, and straight to the
    paediatric chatbot as before the shared menu existed: the family receives the same messages."""
    received = {}
    for way in ("router", "direct"):
        phone = Phone(tmp_path / way, monkeypatch, bots=[])  # its own send, set last
        for text in SCRIPT:
            if way == "router":
                phone.say(text)
            else:
                bot = phone.router.bots["paediatrics"]
                items, _kept = router.unpack(bot, bot.handle(PHONE, text))
                phone.router._items(PHONE, "paediatrics", items, bot.tap_state(PHONE))
        received[way] = phone.got
    check("something was said", len(received["direct"]) > 10, True)
    check("the same messages, in the same order",
          [Phone._words(b) for b in received["router"]], [Phone._words(b) for b in received["direct"]])  # fmt: skip
    check("of the same kinds", [b["type"] for b in received["router"]], [b["type"] for b in received["direct"]])


# ---- the menu from the chatbots' own descriptions -----------------------------------------------


def test_the_menu_is_built_from_each_chatbots_description(check, tmp_path, monkeypatch):
    from dataclasses import replace

    third = replace(SAMPLE_DESCRIPTION, programme="third", name="Third", menu_line="Third chatbot", button="Third")
    fourth = replace(SAMPLE_DESCRIPTION, programme="fourth", name="Fourth", menu_line="Fourth chatbot", button="Fourth")
    bots = [(SAMPLE_DESCRIPTION, FakeBot()), (third, FakeBot()), (fourth, FakeBot())]
    phone = Phone(tmp_path, monkeypatch, bots=bots)
    words = phone.say("hello")[-1]  # after its voice note
    check(
        "numbered in the order they are loaded, the paediatric chatbot first",
        [line for line in words.splitlines() if line[:1].isdigit()],
        ["1. Paediatrics (2 months to 5 years)", "2. Sample chatbot", "3. Third chatbot", "4. Fourth chatbot"],
    )
    check(
        "four chatbots: a list, one row each",
        phone.menu_rows(),
        ["menu:paediatrics", "menu:sample", "menu:third", "menu:fourth"],
    )
    menu = next(b for b in reversed(phone.got) if b["type"] == "interactive")["interactive"]
    check(
        "the list's button and a row's line",
        (menu["action"]["button"], menu["action"]["sections"][0]["rows"][1]["description"]),
        ("Choose", "Sample chatbot"),
    )
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE, "third", "fourth"})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)

    phone.store.set_consent(PHONE, "third", "agreed")  # its consent given before (see test_consent_per_programme)

    phone.store.set_consent(PHONE, "fourth", "agreed")  # its consent given before (see test_consent_per_programme)
    check("a number picks", phone.say("4"), ["sample: first question"])
    check("the fourth chatbot opened", phone.store.route(PHONE)["bot"], "fourth")
    phone.say("menu")
    phone.say("Third", row="menu:third")
    check("a row of the list picks", phone.store.route(PHONE)["bot"], "third")
    phone.say("menu")
    phone.say("third")
    check("its own pick word too (its button)", phone.store.route(PHONE)["bot"], "third")
    phone.say("menu")
    phone.say("۲")
    check("a number in Urdu digits", phone.store.route(PHONE)["bot"], SAMPLE)


def _many(n):
    from dataclasses import replace

    return [
        (
            replace(SAMPLE_DESCRIPTION, programme=f"bot{i}", name=f"Bot {i}", menu_line=f"Bot {i}", button=f"Bot {i}"),
            FakeBot(),
        )
        for i in range(2, n + 1)
    ]


def test_three_chatbots_are_buttons(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bots=_many(3))
    phone.say("hello")
    check("three buttons", phone.menu_buttons(), ["menu:paediatrics", "menu:bot2", "menu:bot3"])


def test_ten_chatbots_are_a_list_of_ten(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bots=_many(10))
    phone.say("hello")
    check("every one a row", phone.menu_rows(), ["menu:paediatrics", *(f"menu:bot{i}" for i in range(2, 11))])


def test_over_ten_the_rest_are_picked_by_number(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bots=_many(11))
    words = phone.say("hello")[-1]  # after its voice note
    check("the list has WhatsApp's ten rows", len(phone.menu_rows()), 10)
    check("the eleventh is in the message, numbered", "11. Bot 11" in words, True)
    registered_for(phone.store, PHONE, {"paediatrics", "bot11"})

    phone.store.set_consent(PHONE, "bot11", "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("11")
    check("and its number picks it", phone.store.route(PHONE)["bot"], "bot11")


def test_consent_per_programme(check, tmp_path, monkeypatch):
    """Each chatbot asks its own consent the first time a number uses it (each is its own study):
    the paediatric one's was given at sign-up, the sample one's is asked when it is first picked."""
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    check("picked for the first time: its own consent", phone.say("2"), [SAMPLE_DESCRIPTION.consent])
    check("not opened before it is given", phone.bot.seen, [])
    check(
        "agreed: its thanks, then it opens",
        phone.say("I agree"),
        ["(audio)", SAMPLE_DESCRIPTION.consent_thanks, "sample: first question"],  # read aloud first
    )
    check("kept for the programme", phone.store.consent(PHONE, SAMPLE), "agreed")
    phone.say("menu")
    check("not asked again", phone.say("2"), ["sample: first question"])


def test_declining_a_programmes_consent(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    phone.say("2")
    check("its own words", phone.say("I don't agree"), [SAMPLE_DESCRIPTION.consent_declined])
    check("the paediatric consent is untouched", phone.store.consent(PHONE, "paediatrics"), "agreed")
    check("and the chatbot was never opened", phone.bot.seen, [])
