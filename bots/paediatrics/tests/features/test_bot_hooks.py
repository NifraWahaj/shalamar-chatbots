"""The router names no chatbot: every chatbot, the paediatric one included, takes
part through the same optional hooks, each tried here with a stand-in chatbot beside the paediatric
one: a reply it waits for, a message after its outcome, a message it cannot open, the case an alert
links to, sign-up in its layout, families staff hold, and its scheduled round.

uv run pytest tests/features/test_bot_hooks.py
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import replace

from helpers import registered_for
from test_router import PHONE, SAMPLE, SAMPLE_DESCRIPTION, FakeBot, Item, Phone

from shalamar import router, staff_actions, urdu


def _ready(phone) -> None:
    """Registered for both, the sample chatbot's consent given, and talking to it."""
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.store.set_consent(PHONE, SAMPLE, "agreed")
    phone.say("hi")
    phone.say("2")


# ---- a reply it waits for ----------------------------------------------------------------------
class Waits(FakeBot):
    waiting = False

    def awaits_reply(self, patient):
        return self.waiting


def test_a_reply_a_chatbot_waits_for_goes_to_it_whatever_the_menu_says(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Waits())
    _ready(phone)
    phone.say("menu")
    check("with nothing awaited, the menu waits", phone.say("hello there") != ["sample heard: hello there"], True)
    phone.say("menu")
    phone.bot.waiting = True
    check("awaited: straight to it, menu or not", phone.say("yes it is better"), ["sample heard: yes it is better"])


def test_a_failing_awaits_hook_is_read_as_no(check, tmp_path, monkeypatch):
    class Breaks(FakeBot):
        def awaits_reply(self, patient):
            raise RuntimeError("broken")

    phone = Phone(tmp_path, monkeypatch, bot=Breaks())
    _ready(phone)
    check("the message still goes where it would", phone.say("still here"), ["sample heard: still here"])


# ---- after its outcome -------------------------------------------------------------------------
class Thanks(FakeBot):
    def follows_outcome(self, patient, text):
        return text.lower().startswith("thank")


def test_after_its_outcome_what_it_still_takes_goes_to_it(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Thanks())
    _ready(phone)
    phone.bot.done = True
    phone.say("one more")  # the outcome reached with this answer
    check("thanks: still its own", phone.say("thank you"), ["sample heard: thank you"])
    check("anything else: the menu", router.MENU in phone.say("something new")[-1], True)


# ---- a message it cannot open ------------------------------------------------------------------
class Reads(FakeBot):
    def unreadable(self, patient, what):
        return [Item("text", f"cannot open: {what}")]


def _voice_note(phone) -> list[str]:
    phone.n += 1
    message = {"from": PHONE, "id": f"w{phone.n}", "type": "audio", "audio": {"id": "x"}}
    start = len(phone.got)
    phone.router.handle(message, None)
    return [phone._words(b) for b in phone.got[start:]]


def test_a_message_it_cannot_open(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Reads())
    _ready(phone)
    check("its own answer, told what it was", _voice_note(phone), ["cannot open: sent a voice note"])
    plain = Phone(tmp_path / "plain", monkeypatch)
    _ready(plain)
    check("without the hook: handed an empty message", _voice_note(plain), ["sample heard: "])


# ---- the case an alert links to ----------------------------------------------------------------
class CrashesOnCase(FakeBot):
    def handle(self, patient, text=None, *, message_id=None):
        raise RuntimeError("broken")

    def case_of(self, patient):
        return "c9"


def test_a_failure_alert_links_to_the_case_the_family_is_on(check, tmp_path, monkeypatch):
    # The programmes on the number, as the WhatsApp service reads them from CHATBOTS.
    from shalamar import programmes
    from shalamar_paediatrics import description as paediatric_description

    monkeypatch.setattr(programmes, "described", lambda: (paediatric_description.DESCRIPTION, SAMPLE_DESCRIPTION))
    phone = Phone(tmp_path, monkeypatch, bot=CrashesOnCase())
    _ready(phone)
    check(
        "the family gets the platform's line", phone.say("hello"), ["(audio)", router.NOT_AVAILABLE]
    )  # read aloud first
    alerts = [a for a in phone.store.alerts() if a["kind"] == "error"]
    check("linked to its case by number", [(a["programme"], a["case_ref"]) for a in alerts], [(SAMPLE, "S-0001")])


def test_the_platform_line_is_agreed_in_urdu(check):
    check("said in Urdu for an Urdu family", urdu.say(router.NOT_AVAILABLE, "ur") != router.NOT_AVAILABLE, True)


# ---- sign-up in its layout, its state on the buttons ---------------------------------------------
class Lays(FakeBot):
    def tap_state(self, patient):
        return "ab12cd34"

    def stale_tap(self, patient):
        return [Item("text", "old button")]

    @staticmethod
    def reply_items(replies):
        from shalamar.reply_items import to_items

        return [replace(i, text=f"[sample] {i.text}") for i in to_items(replies)]


def test_sign_up_about_a_chatbot_is_in_its_layout_with_its_state(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Lays())
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.say("hi")
    check("its consent, laid out as it lays out", phone.say("2"), [f"[sample] {SAMPLE_DESCRIPTION.consent}"])
    buttons = [b["reply"]["id"] for b in phone.got[-1]["interactive"]["action"]["buttons"]]
    check("its state on the buttons", buttons, ["ab12cd34.1", "ab12cd34.2"])


# ---- families staff hold ---------------------------------------------------------------------------
def test_a_chatbot_that_answers_held_families_itself_is_given_their_messages(check, tmp_path, monkeypatch):
    from shalamar import cases, programmes
    from shalamar_paediatrics import description as paediatric_description

    held = replace(
        SAMPLE_DESCRIPTION, stopped_line="Not now. Call 1122.", resumed_line="Back now.", answers_while_held=True
    )
    monkeypatch.setattr(programmes, "described", lambda: (paediatric_description.DESCRIPTION, held))
    bot = FakeBot()
    phone = Phone(tmp_path, monkeypatch, bots=[(held, bot)])
    _ready(phone)
    case = cases.Case(SAMPLE, "c1", cases.number_of(phone.store, SAMPLE, "c1"))
    reach = cases.Reach(phone.store.family_of("whatsapp", PHONE), "whatsapp", PHONE)
    staff_actions.stop(phone.store, case, reach, held, None, by="Dr")
    check("it answers them itself", phone.say("help my child"), ["sample heard: help my child"])


# ---- its scheduled round ---------------------------------------------------------------------------
def test_its_scheduled_round_sends_through_the_platform(check, tmp_path, monkeypatch):
    from shalamar.items import Item as Real

    locks = []

    @contextmanager
    def lock(number):
        locks.append(number)
        yield

    class Rounds(FakeBot):
        def tap_state(self, patient):
            return "ef56ab78"

        def due(self, now, outbox):
            with outbox.lock(PHONE):
                went = outbox.send(
                    PHONE, [Real("choice", "How is she today?", options=[{"id": "ok", "label": "Better"}])]
                )
            return [f"sent {went}", f"template {outbox.template is not None}"]

    phone = Phone(tmp_path, monkeypatch, bot=Rounds(), enrol=False)
    phone.router._lock = lock
    check("what it did, for the log", phone.router.run_round(SAMPLE), ["sent True", "template False"])
    check("under the family's own lock", locks, [PHONE])
    buttons = [b["reply"]["id"] for b in phone.got[-1]["interactive"]["action"]["buttons"]]
    check("its state on its buttons", buttons, ["ef56ab78.ok"])
    check("the paediatric chatbot's round runs too", isinstance(phone.router.run_round("paediatrics"), list), True)


def test_a_round_that_fails_holds_up_no_other(check, tmp_path, monkeypatch):
    class Hangs(FakeBot):
        def __init__(self):
            super().__init__()
            self.release = threading.Event()

        def due(self, now, outbox):
            self.release.wait(5)
            return []

    hangs = Hangs()
    ticks = threading.Event()

    class Ticks(FakeBot):
        def due(self, now, outbox):
            ticks.set()
            return []

    third = replace(SAMPLE_DESCRIPTION, programme="third", name="Third", button="Third", case_prefix="T")
    phone = Phone(tmp_path, monkeypatch, bots=[(SAMPLE_DESCRIPTION, hangs), (third, Ticks())], enrol=False)
    # One round each, ended only once the ticking chatbot's has run (or it never does).
    phone.router.stopping.wait = lambda seconds: ticks.wait(5) and phone.router.stopping.set()
    started = phone.router.run_rounds()
    check("the other chatbot's round ran", ticks.wait(5), True)
    check(
        "one thread each, and one for its medicine reminders",
        sorted(t.name for t in started),
        ["due-paediatrics", "due-sample", "due-third", "reminders-paediatrics"],
    )
    hangs.release.set()
    for t in started:
        t.join(timeout=5)


# ---- paused for every family ------------------------------------------------------------------------
def test_pausing_for_everyone_pauses_every_chatbot(check, tmp_path, monkeypatch):
    """Not only the paediatric chatbot: a plugged-in one is not given messages, not opened, and runs no
    round while it is paused; the family is told the platform's line and told again when it is back."""
    from shalamar import staff_actions

    phone = Phone(tmp_path, monkeypatch)
    _ready(phone)
    staff_actions.pause_everyone(phone.store, "maintenance", "Admin")
    before = list(phone.bot.seen)
    check("told it is not available", phone.say("hello"), ["(audio)", router.NOT_AVAILABLE])  # read aloud first
    check("the chatbot is not given it", phone.bot.seen, before)
    check("told every time", phone.say("hello?"), ["(audio)", router.NOT_AVAILABLE])  # read aloud first
    alerts = [a for a in phone.store.alerts() if a["kind"] == "paused_writing"]
    check("its staff alerted, once", [a["programme"] for a in alerts], [SAMPLE])
    phone.say("menu")
    check("not opened from the menu", phone.say("2"), ["(audio)", router.NOT_AVAILABLE])  # read aloud first
    check("its round does not run", phone.router.run_round(SAMPLE), [])
    staff_actions.resume_everyone(phone.store, "Admin")
    told = [q["text"] for q in phone.store.take_outbox("whatsapp") if q["sender_id"] == PHONE]
    check("told when it is back on", told, [staff_actions._AVAILABILITY["resumed_all"]])


def test_a_slow_round_is_alerted_once_an_hour(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, enrol=False)
    phone.router._round_took(SAMPLE, 30)
    check("a quick one is not", [a for a in phone.store.alerts() if a["kind"] == "round_slow"], [])
    phone.router._round_took(SAMPLE, router.ROUND_SLOW + 1)
    phone.router._round_took(SAMPLE, router.ROUND_SLOW + 5)
    titles = [(a["programme"], a["title"]) for a in phone.store.alerts() if a["kind"] == "round_slow"]
    check("a slow one is, by name, once", titles,
          [(SAMPLE, "The Sample chatbot's check-ins and reminders took over 5 minutes: some may be late")])  # fmt: skip
