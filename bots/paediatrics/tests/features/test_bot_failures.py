"""When a plugged-in chatbot does not fit, or fails on a family's message: it is left out and the
rest start; a reply the router cannot send is alerted rather than dropped; a chatbot that is slow
or fails gets the family its own "not available" line and its own staff an alert, and never holds
up another.

uv run pytest tests/features/test_bot_failures.py
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from helpers import registered_for
from test_router import PHONE, SAMPLE, SAMPLE_DESCRIPTION, FakeBot, Phone

from shalamar import router, whatsapp
from shalamar.store import PlatformStore


@dataclass
class Item:
    kind: str
    text: str
    file: Path | None = None


def _alerts(store, kind):
    return [(a["programme"], a["title"]) for a in store.alerts() if a["kind"] == kind]


# ---------------------------------------------------------------- loading each chatbot on its own
GOOD = """
from shalamar.plug import Description
DESCRIPTION = Description(programme="{programme}", name="{name}", menu_line="{name} chatbot", button="{name}",
    pick_words=frozenset(), register_line="Register first.", case_prefix="{prefix}",
    consent="Do you agree?", consent_agree="I agree", consent_decline="I don't agree", consent_thanks="Thanks.",
    consent_declined="No problem.")
class Bot:
    def handle(self, patient, text=None, *, message_id=None): return []
    def open(self, patient): return []
    def finished(self, patient): return False
def make(data_dir): return Bot()
"""
BROKEN = {
    "fails_on_import": "raise RuntimeError('broken on import')",
    "no_description": "def make(data_dir): return None",
    "long_button": GOOD.format(programme="long", name="A very long button name here", prefix="LO"),
    "make_raises": GOOD.format(programme="raises", name="Raises", prefix="RA")
    + "\ndef make(data_dir): raise OSError('disk')",
    "does_not_fit": GOOD.format(programme="unfit", name="Unfit", prefix="UN") + "\nBot.finished = None",
    "takes_paediatrics": GOOD.format(programme="paediatrics", name="Copy", prefix="PA"),
    "same_prefix": GOOD.format(programme="twin", name="Twin", prefix="GO"),
    "long_menu_line": GOOD.format(programme="wordy", name="Wordy", prefix="WO").replace(
        'menu_line="Wordy chatbot"',
        'menu_line="' + "A menu line far too long for the small line under a list row " * 2 + '"',
    ),
}
REASONS = {
    "fails_on_import": "broken on import",
    "no_description": "DESCRIPTION is a NoneType",
    "long_button": "longer than WhatsApp's 20 characters",
    "make_raises": "OSError: disk",
    "does_not_fit": "it has no finished()",
    "takes_paediatrics": "already on the shared number",
    "same_prefix": "case prefix 'GO' is already another chatbot's",
    "long_menu_line": "menu_line",
}


@pytest.fixture
def modules(tmp_path, monkeypatch):
    """Chatbot modules to list in CHATBOTS: one good, and one broken in each way."""
    folder = tmp_path / "bots"
    folder.mkdir()
    (folder / "good_bot.py").write_text(GOOD.format(programme="good", name="Good", prefix="GO"))
    for name, code in BROKEN.items():
        (folder / f"{name}.py").write_text(code)
    monkeypatch.syspath_prepend(str(folder))
    return ["good_bot", *BROKEN]


def test_each_chatbot_is_loaded_on_its_own(check, tmp_path, modules):
    from shalamar import plug

    loaded, left = plug.load(modules, tmp_path, taken={"paediatrics"})
    check("the good one is loaded, whatever the others do", [one.description.programme for one in loaded], ["good"])
    reasons = {gone.module: gone.problem for gone in left}
    for module, says in REASONS.items():
        check(f"{module} is left out, saying why", says in reasons.get(module, ""), True)


def test_the_service_starts_without_the_ones_that_fail(check, tmp_path, monkeypatch, modules):
    from types import SimpleNamespace

    from shalamar import settings

    real = settings.get()
    monkeypatch.setattr(
        settings,
        "get",
        lambda: SimpleNamespace(**{**real.model_dump(), "chatbots": ",".join(["shalamar_paediatrics.bot", *modules])}),
    )
    store = PlatformStore(tmp_path / "triage.db")
    built = whatsapp.make_router(store)
    check("the paediatric chatbot and the good one", list(built.described), ["paediatrics", "good"])
    titles = [a["title"] for a in store.alerts() if a["kind"] == "bot_left_out"]
    check("staff are told of each one left out", len(titles), len(BROKEN))
    check(
        "by name where its description was read",
        "The Unfit chatbot is switched off: it does not fit the platform" in titles,
        True,
    )


def test_the_service_is_built_with_every_chatbot_listed(check, tmp_path):
    from shalamar import plug, programmes, settings

    built = whatsapp.make_router(PlatformStore(tmp_path / "triage.db"))
    check("none is left out", len(built.bots), len(plug.listed(settings.get().chatbots)))
    known = list(programmes.known())
    check("each described and running, in the listed order", (list(built.described), list(built.bots)), (known, known))


# ---------------------------------------------------------------- a reply that cannot be sent
class BrokenReply(FakeBot):
    def __init__(self, items):
        super().__init__()
        self.items = items

    def handle(self, patient, text=None, *, message_id=None):
        return self.items


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        (Item("sticker", "hi"), "kind 'sticker'"),
        (Item("text", "  "), "a text with no words"),
        (Item("voice", "", Path("/no/such/file.ogg")), "a voice note with no file to send"),
        (Item("video", "watch", None), "a video with no file to send"),
    ],
)
def test_a_reply_the_router_cannot_send_is_alerted_not_dropped(check, tmp_path, monkeypatch, item, problem):
    bot = BrokenReply([Item("text", "before"), item, Item("text", "after")])
    phone = Phone(tmp_path, monkeypatch, bot=bot)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")
    check("the rest still reaches the family", phone.say("yes"), ["before", "after"])
    check("its programme's staff are alerted", _alerts(phone.store, "bad_reply"), [(SAMPLE, router.BROKEN_ITEM)])
    detail = next(a["detail"] for a in phone.store.alerts() if a["kind"] == "bad_reply")
    check(
        "saying what was wrong",
        (detail.startswith(f"{SAMPLE_DESCRIPTION.name} chatbot: "), problem in detail),
        (True, True),
    )


def test_a_good_voice_note_is_not_alerted(check, tmp_path, monkeypatch):
    note = tmp_path / "note.ogg"
    note.write_bytes(b"OggS")
    phone = Phone(tmp_path, monkeypatch, bot=BrokenReply([Item("voice", "", note)]))
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")
    check("sent", phone.say("yes"), ["(audio)"])
    check("no alert", _alerts(phone.store, "bad_reply"), [])


# ---------------------------------------------------------------- the could-not-answer alert
class Crashes(FakeBot):
    def handle(self, patient, text=None, *, message_id=None):
        raise RuntimeError("the sample chatbot broke")


def _through_the_webhook(phone, monkeypatch, text, n):
    monkeypatch.setattr(whatsapp, "ROUTER", phone.router)
    message = {"from": PHONE, "id": f"wamid.F{n}", "type": "text", "text": {"body": text}}
    whatsapp.process(phone.router, json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode())


def test_a_chatbot_failure_alerts_its_own_staff(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Crashes())
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")
    _through_the_webhook(phone, monkeypatch, "yes", 1)
    check("filed under its programme only", [p for p, _ in _alerts(phone.store, "error")], [SAMPLE])
    paediatric = phone.store.alerts(programmes={"paediatrics"})
    check("paediatric staff do not see it", [a for a in paediatric if a["kind"] == "error"], [])


def test_a_failure_before_any_chatbot_alerts_every_programme_of_the_number(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")

    def menu_breaks(sender):
        raise RuntimeError("the menu broke")

    monkeypatch.setattr(phone.router, "_menu", menu_breaks)
    _through_the_webhook(phone, monkeypatch, "hello", 2)
    check(
        "both programmes' staff", sorted(p for p, _ in _alerts(phone.store, "error")), sorted(["paediatrics", SAMPLE])
    )


def test_a_paediatric_failure_still_alerts_paediatric_staff(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("1")

    def breaks(patient, text=None, *, message_id=None):
        raise RuntimeError("the paediatric chatbot broke")

    monkeypatch.setattr(phone.router.bots["paediatrics"], "handle", breaks)
    _through_the_webhook(phone, monkeypatch, "cough", 3)
    check("filed under paediatrics", [p for p, _ in _alerts(phone.store, "error")], ["paediatrics"])


# ---------------------------------------------------------------- slow or failing, on its own threads
class Slow(FakeBot):
    """Answers after `seconds`, or not until released."""

    def __init__(self, seconds: float | None) -> None:
        import threading

        super().__init__()
        self.seconds, self.release = seconds, threading.Event()

    def handle(self, patient, text=None, *, message_id=None):
        self.seen.append(text or "")
        self.release.wait(self.seconds)
        return [Item("text", f"late: {text}")]


def _quick(phone, bot, seconds=0.3):
    from dataclasses import replace

    phone.router.described[SAMPLE] = replace(SAMPLE_DESCRIPTION, time_limit=seconds)
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})

    phone.store.set_consent(PHONE, SAMPLE, "agreed")  # its consent given before (see test_consent_per_programme)
    phone.say("hi")
    phone.say("2")


def test_a_failing_chatbot_gets_the_family_its_own_line(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Crashes())
    _quick(phone, phone.bot)
    check(
        "the platform's 'not available' line", phone.say("yes"), ["(audio)", router.NOT_AVAILABLE]
    )  # read aloud first
    check("and its staff the alert", _alerts(phone.store, "error"), [(SAMPLE, router.COULD_NOT_ANSWER)])


def test_a_slow_chatbot_is_cut_off_and_its_late_answer_never_sent(check, tmp_path, monkeypatch):
    import time

    phone = Phone(tmp_path, monkeypatch, bot=Slow(1.0))
    _quick(phone, phone.bot, seconds=0.2)
    check(
        "the family is told it is not available", phone.say("yes"), ["(audio)", router.NOT_AVAILABLE]
    )  # read aloud first
    check(
        "its staff are alerted, by its name",
        _alerts(phone.store, "bot_slow"),
        [(SAMPLE, "The Sample chatbot took too long to answer a family: please phone them")],
    )
    sent = len(phone.got)
    time.sleep(1.2)
    check("its answer, when it comes, is not sent", len(phone.got), sent)


def test_a_hanging_chatbot_holds_up_only_itself(check, tmp_path, monkeypatch):
    import threading

    phone = Phone(tmp_path, monkeypatch, bot=Slow(None))
    _quick(phone, phone.bot, seconds=0.2)
    for n in range(router.THREADS + 1):  # every one of its threads is held, and one more waits
        phone.say(f"stuck {n}")
    check(
        "each was cut off",
        phone.got[-1:],
        [{"type": "text", "text": {"body": router.NOT_AVAILABLE}}],
    )
    other = threading.Thread(target=lambda: phone.say("menu"))
    other.start()
    other.join(timeout=5)
    check("the platform still answers at once", other.is_alive(), False)
    check("and the paediatric chatbot answers too", any("Zara" in w for w in phone.say("1")), True)
    phone.bot.release.set()
    import time

    time.sleep(0.5)
    check(
        "the message that waited for a thread was never given to it",
        [t for t in phone.bot.seen if t.startswith("stuck")],
        [f"stuck {n}" for n in range(router.THREADS)],
    )


def test_a_number_with_no_programme_known_goes_to_registry_staff(check, tmp_path):
    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(tmp_path / "a.db")
    router.alert_programmes(store, [], "error", router.COULD_NOT_ANSWER, level="bad", sender_id="923001", key="k")
    rows = [a for a in store.alerts() if a["kind"] == "error"]
    check("one alert, for registry staff only", [(a["programme"], a["for_role"]) for a in rows], [("", "registry")])
    check(
        "not shown to a programme's doctors or administrators",
        [a for a in store.alerts(admin=True, registry=False, programmes={"paediatrics"}) if a["kind"] == "error"],
        [],
    )


def test_the_paediatric_description_fits_whatsapp(check):
    """Its own lines pass the same start-up check, in English and in Urdu (words are never cut)."""
    from shalamar import plug
    from shalamar_paediatrics.description import DESCRIPTION

    check("no problem", plug.description_problem(DESCRIPTION), None)


# ------------------------------------------- nothing of the answer can go (Nifra, 23 Dec 2026; H4, H5)
@pytest.mark.parametrize(
    "items",
    [[], [Item("text", "x" * 5000)], [Item("sticker", "hi")]],
    ids=["no answer", "too long", "unreadable"],
)
def test_an_answer_that_cannot_go_gets_the_not_available_line_and_an_alert(check, tmp_path, monkeypatch, items):
    phone = Phone(tmp_path, monkeypatch, bot=BrokenReply(items))
    registered_for(phone.store, PHONE, {"paediatrics", SAMPLE})
    phone.store.set_consent(PHONE, SAMPLE, "agreed")
    phone.say("hi")
    phone.say("2")
    said = [w for w in phone.say("yes") if w != "(audio)"]
    check("the family is told it is not available", said, [router.NOT_AVAILABLE])
    check("its staff are alerted", (SAMPLE, router.COULD_NOT_ANSWER) in _alerts(phone.store, "error"), True)


class Exits(FakeBot):
    def handle(self, patient, text=None, *, message_id=None):
        raise SystemExit(0)


def test_a_chatbot_that_exits_is_answered_for(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, bot=Exits())
    _quick(phone, phone.bot)
    check("the platform's line", [w for w in phone.say("yes") if w != "(audio)"], [router.NOT_AVAILABLE])
    check("and its staff the alert", _alerts(phone.store, "error"), [(SAMPLE, router.COULD_NOT_ANSWER)])
