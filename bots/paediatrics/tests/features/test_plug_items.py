"""Plug items: what any chatbot sends, and how the platform sends it on WhatsApp (src/shalamar/items.py).

    uv run pytest tests/features/test_plug_items.py

Text, voice notes, clips, pictures, buttons, lists and map pins, for every chatbot. Words are never
cut: a choice that does not fit buttons goes as a list, one that fits neither as numbered text the
family answers with a number (read back as that option), and staff are alerted.
What cannot be sent at all is held back with an alert, and the rest still goes. A chatbot that
tells its question's state apart gets old buttons handed to it as such.
"""

from pathlib import Path

from helpers import registered_for
from test_router import PHONE, SAMPLE, FakeBot, Phone

from shalamar import items, router, translation, whatsapp
from shalamar.items import Item
from shalamar_paediatrics.paths import MEDIA

ROOT = Path(__file__).resolve().parents[4]  # the project folder
PICTURE = MEDIA / "chest_indrawing.jpg"
CLIP = MEDIA / "skin_pinch.mp4"


class Says(FakeBot):
    """A stand-in chatbot that answers each message with the items it is given."""

    def __init__(self, *answers: list) -> None:
        super().__init__()
        self.answers = list(answers)

    def handle(self, patient, text=None, *, message_id=None):
        self.seen.append(text or "")
        return self.answers.pop(0) if self.answers else [Item("text", f"heard: {text}")]


def opened(tmp_path, monkeypatch, bot) -> Phone:
    phone = Phone(tmp_path, monkeypatch, bot=bot)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.store.set_consent(PHONE, SAMPLE, "agreed")
    phone.say("hi")
    phone.say("2")  # the sample chatbot, from the menu
    return phone


def alerts(store) -> list[tuple[str, str]]:
    return [(a["programme"], a["title"]) for a in store.alerts() if a["kind"] == "bad_reply"]


def test_every_kind_as_whatsapp_sends_it(check):
    upload = lambda path: f"MEDIA-{path.name}"  # noqa: E731

    def sent(item, token=""):
        out = items.render(item, token, upload)
        return out if isinstance(out, str) else out.bodies

    check("text", sent(Item("text", "Hello")), [{"type": "text", "text": {"body": "Hello"}}])
    check("a voice note", sent(Item("voice", file=CLIP)), [{"type": "audio", "audio": {"id": "MEDIA-skin_pinch.mp4"}}])
    check(
        "a clip, with words under it",
        sent(Item("video", "Watch this", file=CLIP)),
        [{"type": "video", "video": {"id": "MEDIA-skin_pinch.mp4", "caption": "Watch this"}}],
    )
    check(
        "a picture",
        sent(Item("image", file=PICTURE)),
        [{"type": "image", "image": {"id": "MEDIA-chest_indrawing.jpg"}}],
    )
    place = {"latitude": 31.5, "longitude": 74.3, "name": "Shalamar Hospital", "address": "Shalimar Link Road"}
    check("a map pin", sent(Item("location", place=place)), [{"type": "location", "location": place}])
    yes_no = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]
    buttons = sent(Item("choice", "Any fever?", options=yes_no), "abc12345")[0]["interactive"]
    check("up to three options: buttons", buttons["type"], "button")
    check(
        "each id carries the state",
        [b["reply"]["id"] for b in buttons["action"]["buttons"]],
        ["abc12345.yes", "abc12345.no"],
    )
    four = [{"id": str(i), "label": f"Option {i}"} for i in range(4)]
    listed = sent(Item("choice", "Which one?", options=four, list_button="Pick", section="Options"))[0]["interactive"]
    check("four: a list, with its button word and heading", (listed["type"], listed["action"]["button"],
          listed["action"]["sections"][0]["title"]), ("list", "Pick", "Options"))  # fmt: skip
    check(
        "a list asked for",
        sent(Item("choice", "Any fever?", options=yes_no, as_list=True))[0]["interactive"]["type"],
        "list",
    )
    check("a picture that does not upload is left out", items.render(Item("image", file=PICTURE)).bodies, [])


def test_what_cannot_be_sent_is_held_back_and_staff_told(check, tmp_path, monkeypatch):
    phone = opened(tmp_path, monkeypatch, Says([Item("text", ""), Item("image", file=tmp_path / "gone.jpg"),
                                                Item("dance"), Item("text", "This still goes.")]))  # fmt: skip
    words = phone.say("hello")
    check("the rest still goes", words, ["This still goes."])
    check(
        "staff of that chatbot told, once for each",
        alerts(phone.store),
        [(SAMPLE, router.BROKEN_ITEM)] * 3,
    )


def test_a_choice_that_fits_no_buttons_goes_as_numbered_text(check, tmp_path, monkeypatch):
    long = [{"id": f"opt{i}", "label": f"A rather long option number {i}"} for i in range(3)]
    phone = opened(
        tmp_path, monkeypatch, Says([Item("text", "First the advice."), Item("choice", "Which one?", options=long)])
    )
    words = phone.say("hello")
    check(
        "the advice, then the question with numbered options",
        words,
        [
            "First the advice.",
            "Which one?\n\n1. A rather long option number 0\n2. A rather long option number 1\n"
            "3. A rather long option number 2\n\nReply with the number of your answer.",
        ],
    )
    check("staff are not alerted: it is logged for developers", alerts(phone.store), [])
    phone.say("2")
    check("the family's number reaches the chatbot as that option", phone.bot.seen[-1], "opt1")
    phone.say("2")
    check("a later number is just a number", phone.bot.seen[-1], "2")


def test_numbered_answers_in_urdu_digits(check, tmp_path, monkeypatch):
    long = [{"id": f"opt{i}", "label": f"A rather long option number {i}"} for i in range(11)]
    phone = opened(tmp_path, monkeypatch, Says([Item("choice", "Which one?", options=long)]))
    phone.say("hello")
    phone.say("۱۱")
    check("۱۱ is the eleventh", phone.bot.seen[-1], "opt10")


def test_a_newer_question_replaces_the_numbered_one(check, tmp_path, monkeypatch):
    long = [{"id": f"opt{i}", "label": f"A rather long option number {i}"} for i in range(3)]
    short = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]
    phone = opened(tmp_path, monkeypatch, Says([Item("choice", "Which one?", options=long)]))
    phone.say("hello")  # the long question, numbered
    phone.router._items(PHONE, SAMPLE, [Item("choice", "Any fever?", options=short)])  # say, a check-in, with buttons
    phone.say("1")
    check("a typed 1 is not read as the numbered option any more", phone.bot.seen[-1], "1")


def test_the_number_line_is_agreed_in_urdu(check):
    check("agreed Urdu", translation.say(items.NUMBER_LINE, "ur"), "اپنے جواب کا نمبر لکھ کر بھیجیں۔")


def test_in_urdu_the_limits_count_what_whatsapp_gets(check):
    """An English name followed by Urdu gets an invisible right-to-left mark (translation.right_to_left),
    and WhatsApp counts it."""

    def shown(words):
        return translation.right_to_left(translation.say(words, "ur"))

    label = "Fatima Zahra (11 مہینے)"  # 22 characters, 23 with its mark
    out = items.render(Item("choice", "کون؟", options=[{"id": "1", "label": label}]), "", None, shown)
    check("too long for a button once marked: a list", out.bodies[0]["interactive"]["type"], "list")


class Stateful(Says):
    """A chatbot that tells its question's state apart."""

    def __init__(self) -> None:
        super().__init__()
        self.state = "aaaaaaaa"
        self.stale = 0

    def tap_state(self, patient):
        return self.state

    def stale_tap(self, patient):
        self.stale += 1
        return [Item("text", "That was an earlier question.")]

    def handle(self, patient, text=None, *, message_id=None):
        self.seen.append(text or "")
        return [Item("choice", "Any fever?", options=[{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}])]


def test_old_buttons_for_a_chatbot_that_tells_states_apart(check, tmp_path, monkeypatch):
    bot = Stateful()
    phone = opened(tmp_path, monkeypatch, bot)
    phone.say("hello")
    last = phone.got[-1]["interactive"]["action"]["buttons"]
    check("its buttons carry its state", [b["reply"]["id"] for b in last], ["aaaaaaaa.yes", "aaaaaaaa.no"])
    phone.say("Yes", tap="aaaaaaaa.yes")
    check("a tap on the live question is its answer, without the state", bot.seen[-1], "yes")
    bot.state = "bbbbbbbb"
    words = phone.say("No", tap="aaaaaaaa.no")
    check("an old button goes to its stale_tap", (bot.stale, words), (1, ["That was an earlier question."]))


def test_a_chatbot_without_states_gets_ids_as_they_are(check, tmp_path, monkeypatch):
    phone = opened(tmp_path, monkeypatch, Says([Item("choice", "Any fever?", options=[{"id": "yes", "label": "Yes"}])]))
    phone.say("hello")
    check("no state in front", phone.got[-1]["interactive"]["action"]["buttons"][0]["reply"]["id"], "yes")


def test_the_whatsapp_code_holds_no_chatbots_layout_or_wording(check):
    """The Paediatrics layout, result wording and media moved to the chatbot's side
    (wording/items.py, conversation/flow.py)."""
    text = (ROOT / "src" / "shalamar" / "whatsapp.py").read_text(encoding="utf-8")
    for gone in ("as_messages", "result_text", '"Children"', "I can only read written messages", "state_token"):
        check(f"no {gone}", gone in text, False)
    check("its send still applies a family's Urdu", "translation.message(" in text, True)
    for name in ("items.py", "reply_items.py"):
        code = (ROOT / "src" / "shalamar" / name).read_text(encoding="utf-8")
        check(f"{name} uses nothing of a chatbot's", ("paediatric_" in code, "conversation" in code), (False, False))
    check("whatsapp is still used", whatsapp.CHANNEL, "whatsapp")
