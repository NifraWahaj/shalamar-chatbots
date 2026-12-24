"""An emergency typed at any point is answered and staff alerted, whichever chatbot is open
(src/shalamar/emergencies.py). The words here are made up: the real list is empty until Nifra and a
Shalamar doctor agree it.

    uv run pytest tests/features/test_shared_emergency.py
"""

import pytest
from platform_phone import PHONE, Phone

from shalamar import emergencies
from shalamar.replies import Reply
from shalamar.router import EMERGENCY, EMERGENCY_ALERT

HELP = EMERGENCY["reply"]
PIN = "(location)"


@pytest.fixture(autouse=True)
def made_up(monkeypatch):
    monkeypatch.setattr(emergencies, "words", lambda: (frozenset({"purple smoke", "isnt glowing"}), frozenset({"zap"})))


@pytest.fixture
def phone(tmp_path, monkeypatch):
    return Phone(tmp_path, monkeypatch)


def alerts(phone) -> list[tuple[str, str]]:
    rows = phone.store.db.execute("SELECT programme, detail FROM alert WHERE title=? ORDER BY id", (EMERGENCY_ALERT,))
    return [(r["programme"], r["detail"]) for r in rows]


@pytest.mark.parametrize(
    ("said", "is_one"),
    [
        ("There is PURPLE  smoke!!", True),
        ("purple-smoke everywhere", True),
        ("it isn\u2019t glowing", True),
        ("Zap.", True),
        ("please zap it", False),
        ("purple smoker", False),
        ("the smoke is purple", False),
        ("", False),
    ],
)
def test_what_counts(said, is_one):
    assert emergencies.found(said) is is_one


def test_first_message_and_at_the_menu(check, phone):
    phone.ready({"sample", "other"})
    check("the first message ever", phone.say("purple smoke"), [HELP, PIN])
    check("both programmes' staff, each once", alerts(phone), [("sample", "purple smoke"), ("other", "purple smoke")])
    phone.say("menu")
    check("at the menu", phone.say("purple smoke"), [HELP, PIN])
    check("not alerted twice within the hour", len(alerts(phone)), 2)
    check("the menu is as it was", phone.say("1"), ["Sample: first question"])


def test_inside_a_chatbot_with_no_reply_of_its_own(check, phone):
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    check("the platform's", phone.say("purple smoke"), [HELP, PIN])
    check("the chatbot was not given it", "purple smoke" in phone.bots["sample"].seen[PHONE], False)
    check("and carries on", phone.say("I am back"), ["Sample heard: I am back"])


def test_before_another_chatbots_waiting_question(check, phone):
    """`awaits_reply` takes every message, "menu" too: an emergency comes first."""
    phone.ready({"sample", "other"})
    phone.bots["other"].awaits_reply = lambda patient: True
    check("answered", phone.say("purple smoke"), [HELP, PIN])


def test_a_chatbots_own_reply(check, phone):
    phone.ready({"sample"})
    asked = []
    phone.bots["sample"].emergency = lambda c, n, text: asked.append(text) or [Reply("note", "Sample says go now.")]
    check("its own, and no other", phone.say("purple smoke"), ["Sample says go now."])
    check("it alerts its own staff", (asked, alerts(phone)), (["purple smoke"], []))


@pytest.mark.parametrize("how", ["crashes", "nothing", "slow"])
def test_a_chatbot_that_does_not_answer(check, phone, monkeypatch, how):
    phone.ready({"sample"})

    def emergency(c, n, text):
        if how == "crashes":
            raise RuntimeError("broke")
        if how == "slow":
            phone.bots["sample"].release.wait(5)
        return None

    monkeypatch.setattr("shalamar.router.EMERGENCY_WAIT", 0.2)
    phone.bots["sample"].emergency = emergency
    check("the platform's", phone.say("purple smoke"), [HELP, PIN])
    phone.bots["sample"].release.set()
    check("one alert", alerts(phone), [("sample", "purple smoke")])


@pytest.mark.parametrize("state", ["stopped", "paused", "withdrawn", "declined", "not asked", "a new code waits"])
def test_whatever_staff_or_the_family_have_done(check, phone, state):
    phone.ready({"sample"})
    if state == "stopped":
        phone.store.hold(phone.store.household_for("phone", PHONE), "sample", by="x")
    elif state == "paused":
        phone.store.pause(by="x", reason="maintenance")
    elif state in ("withdrawn", "declined"):
        phone.store.set_consent(PHONE, "sample", state)
    elif state == "not asked":
        phone.store.db.execute("DELETE FROM consent")
    else:
        phone.code("sample", "s-sample")
    check(state, phone.say("purple smoke"), [HELP, PIN])
    words = "purple smoke" if state in ("stopped", "paused", "a new code waits") else ""
    check("words only with consent", alerts(phone), [("sample", words)])


def test_never_for_a_number_that_was_not_let_in(check, phone):
    phone.register({"sample"})
    check("waiting for its first code", HELP in phone.say("purple smoke"), False)
    check("not registered", HELP in phone.say("purple smoke", phone="923000007999"), False)
    phone.unlock("sample")
    phone.store.grant_access(PHONE)
    phone.store.set_enabled(PHONE, False)
    check("switched off", HELP in phone.say("purple smoke"), False)
    check("no alert", alerts(phone), [])


def test_only_programmes_it_has_had_open(check, phone):
    phone.ready({"sample"})
    phone.store.set_programmes(PHONE, {"sample", "other"})
    phone.say("purple smoke")
    check("not the one still waiting for its first code", alerts(phone), [("sample", "purple smoke")])


def test_a_tapped_button_is_not_read(check, phone):
    phone.ready({"sample", "other"})
    check("only typed words", HELP in phone.say("purple smoke", tap="menu:sample"), False)


def test_every_chatbot_runs_with_no_words(check, tmp_path, monkeypatch):
    """Nifra, 23 Dec 2026: an empty list stops no chatbot; what is typed is each chatbot's to answer."""
    monkeypatch.setattr(emergencies, "words", lambda: (frozenset(), frozenset()))
    phone = Phone(tmp_path, monkeypatch)
    phone.ready({"sample", "other"})
    check("both run", list(phone.router.bots), ["sample", "other"])
    phone.say("hi")
    phone.say("2")
    check("the open chatbot answers as it does", phone.say("purple smoke"), ["Other heard: purple smoke"])


def test_the_words_are_read_from_each_languages_folder(check, tmp_path, monkeypatch):
    monkeypatch.undo()
    real = emergencies.words.__wrapped__
    monkeypatch.setattr(emergencies, "ROOT", tmp_path)
    (tmp_path / "languages" / "ur").mkdir(parents=True)
    (tmp_path / "languages" / "ur" / "emergencies.yaml").write_text(
        "phrases: [Purple  Smoke, دھواں]\nwhole_message: [zap!]\n", encoding="utf-8"
    )
    check("tidied", real(), (frozenset({"purple smoke", "دھواں"}), frozenset({"zap"})))
