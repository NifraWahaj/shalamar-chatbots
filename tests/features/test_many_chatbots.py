"""Ten chatbots on one number: one that fails, hangs or does not start is said to, by name, and never
holds up the others.

    uv run pytest tests/features/test_many_chatbots.py
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import Phone
from standin import describe

from shalamar import accounts, bot_states, cases, health, plug, router, web

NAMES = ("Sample", "Other", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten")
PREFIXES = ("S", "O", "TH", "FO", "FI", "SI", "SE", "EI", "NI", "TE")
TEN = tuple(describe(n.lower(), p, n) for n, p in zip(NAMES, PREFIXES, strict=True))
V2 = "/api/v2"
PW = "a-long-test-password"


@pytest.fixture
def ten(tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, TEN)
    monkeypatch.setattr(health, "status", lambda force=False: {
        "checked_at": "2026-12-28T09:00:00+00:00", "ok": True,
        "items": [{"name": health.BOT_CHECK, "state": phone.service, "detail": ""}],
    })  # fmt: skip
    phone.service = "ok"
    phone.router.states.publish(tmp_path / bot_states.FILE)
    return phone


@pytest.fixture
def status(ten, tmp_path):
    """System status as a doctor of Sample sees it, and their client."""
    app = web.create_app(ten.store, chatbots=ten.loaded, frontend_dist=tmp_path)
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(ten.store, boss, "dr", "Dr", ["doctor"], PW, job_title="medical_officer", works_in=["sample"])
    client = TestClient(app)
    assert client.post(V2 + "/auth/login", json={"username": "dr", "password": PW}).status_code == 200
    return client, lambda: client.get(V2 + "/system/status").json()


def _wrong(got: dict) -> list[tuple[str, str]]:
    return [(c["name"], c["detail"]) for c in got["chatbots"] if c["state"] != "working"]


def test_a_failing_chatbot_is_named_until_it_answers_again(check, ten, status):
    ten.ready({"sample", "other"})
    check("all ten working", (status[1]()["state"], len(status[1]()["chatbots"]), _wrong(status[1]())), ("ok", 10, []))
    ten.say("menu")
    ten.say("1")
    ten.bots["sample"].crash = True
    ten.say("hello")
    got = status[1]()
    check("named, and a failure", (got["state"], _wrong(got)), ("fail", [("Sample", bot_states.SAYS["answer"])]))
    check("the other checks are still fine", got["checks_state"], "ok")
    ten.bots["sample"].crash = False
    ten.say("hello")
    check("cleared by its next answer", (status[1]()["state"], _wrong(status[1]())), ("ok", []))


def test_one_paused_alone_or_the_service_down(check, ten, status):
    from shalamar import staff_actions

    staff_actions.pause_everyone(ten.store, "maintenance", by="Admin", programme="nine")
    got = status[1]()
    check("one paused is a failure too", (got["state"], _wrong(got)), ("fail", [("Nine", "")]))
    ten.service = "fail"
    check("none works without the service", {d for _, d in _wrong(status[1]())}, {bot_states.SERVICE_DOWN})


def test_one_that_did_not_start(check, tmp_path):
    left = [plug.LeftOut("a.b", "OSError: disk", TEN[8]), plug.LeftOut("no.such", "ImportError: no.such")]
    path = tmp_path / bot_states.FILE
    bot_states.BotStates(left).publish(path)
    shown = bot_states.shown(path, TEN, [], service_up=True)
    check("by name, or by its module", [c["name"] for c in shown if c["state"] == "problem"], ["Nine", "no.such"])
    check("no technical words in the file", "disk" in path.read_text(), False)
    path.write_text("not json")
    check("an unreadable file is no failure", {c["state"] for c in bot_states.shown(path, TEN, [], service_up=True)},
          {"working"})  # fmt: skip


def test_one_that_hangs_holds_up_no_other_chatbots_families(check, ten):
    ten.ready({"sample"})
    ten.say("menu")
    ten.say("1")
    release = threading.Event()
    for name in ("nine", "ten"):
        ten.bots[name].awaits_reply = lambda patient: release.wait(30)
    started = time.monotonic()
    said = ten.say("hello")
    took = time.monotonic() - started
    release.set()
    check("answered by its own chatbot, at once", (said[-1], took < 1), ("Sample heard: hello", True))


def test_cases_that_cannot_be_listed_are_said_to_be_missing(check, ten, status, monkeypatch):
    client = status[0]
    ten.ready({"sample"})
    ten.say("menu")
    ten.say("1")

    def missing():
        rows = client.get(V2 + "/cases").json()
        return len(rows), client.get(V2 + "/programmes/without-cases").json()

    check("listed", missing(), (1, []))

    def broken():
        raise RuntimeError("broken")

    monkeypatch.setattr(ten.bots["sample"], "cases", broken)
    check("missing, by name", missing(), (0, ["Sample"]))
    monkeypatch.undo()


def test_several_that_hang_are_waited_for_once(check, ten, monkeypatch):
    monkeypatch.setattr(cases, "CASES_WAIT", 0.5)
    release = threading.Event()
    for name in ("eight", "nine", "ten"):
        ten.bots[name].cases = lambda: release.wait(30) or []
    calls = plug.Calls(ten.loaded)
    everyone = {"roles": ["doctor"], "programmes": [d.programme for d in TEN]}
    started = time.monotonic()
    cases.case_rows(ten.store, calls, everyone)
    took = time.monotonic() - started
    release.set()
    check("one wait, not three", took < 1.2, True)
    check("the three are missing", cases.without_cases(calls, everyone), ["Eight", "Nine", "Ten"])


def test_rounds_that_keep_failing_are_alerted(check, ten):
    def alerts():
        return [a["title"] for a in ten.store.alerts() if a["kind"] == "round_failed"]

    for n in range(1, router.ROUND_FAILS):
        ten.router._round_went("nine", "due", n)
    check("not for one or two", alerts(), [])
    for n in range(router.ROUND_FAILS, router.ROUND_FAILS + 3):
        ten.router._round_went("nine", "due", n)
    check("then once", alerts(), [router.ROUND_FAILED.format(name="Nine")])
    check("a good round of the other kind does not clear it", _state(ten, "nine", "reminders"), "problem")
    check("its own does", _state(ten, "nine", "due"), "working")


def _state(ten, programme: str, went_well: str) -> str:
    ten.router._round_went(programme, went_well, 0)
    rows = bot_states.shown(ten.router.states._path, TEN, [], service_up=True)
    return next(r["state"] for r in rows if r["programme"] == programme)


@pytest.mark.parametrize(
    ("same", "says"),
    [
        ({"name": "sample"}, "name 'sample'"),
        ({"button": "Sample"}, "menu word 'sample'"),
        ({"pick_words": frozenset({"Sample"})}, "menu word 'sample'"),
    ],
)
def test_two_chatbots_a_family_could_not_tell_apart(check, same, says):
    check("refused, saying why", says in (plug._same_as(replace(TEN[1], **same), [TEN[0]]) or ""), True)
    check("two that differ are fine", plug._same_as(TEN[1], [TEN[0]]), None)
