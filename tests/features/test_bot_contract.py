"""Every chatbot in bots/ keeps the contract the router relies on
(src/shalamar/router.py: `Bot` and `Item`).

    uv run pytest tests/features/test_bot_contract.py

Each is loaded as the platform loads it (plug.load), whatever CHATBOTS lists, so a chatbot added to
bots/ is checked here without changing this file. Each is taken through a short sample chat:
opened from the menu, a greeting, a few answers, a new check. Every message it returns must be one
the router can send as it is meant (src/shalamar/items.py): of a known kind, with its words, file or
options, and within WhatsApp's limits.
"""

import tomllib
from pathlib import Path

import pytest

from shalamar import items as shapes
from shalamar import plug, programmes, router, settings
from shalamar.store import PlatformStore

ROOT = Path(__file__).resolve().parents[2]
PATIENT = "923009990077"
# A short chat any bot can be given: it need not understand it, only answer within the contract.
SAMPLE = ["hi", "1", "1", "2", "not sure", "1", "new check", "1"]


def _modules() -> list[str]:
    """Each chatbot in bots/, by its package's `bot` module."""
    return [
        tomllib.loads(p.read_text(encoding="utf-8"))["project"]["name"].replace("-", "_") + ".bot"
        for p in sorted(ROOT.glob("bots/*/pyproject.toml"))
    ]


def _problems(items) -> list[str]:
    out = []
    if not isinstance(items, list):
        return [f"returned {type(items).__name__}, not a list"]
    for i, item in enumerate(items):
        made = shapes.render(item, upload=lambda file: "media-id")
        if isinstance(made, str):
            out.append(f"item {i}: {made}")
        elif made.numbered is not None:
            out.append(f"item {i}: a choice that fits neither WhatsApp's buttons nor its list")
    return out


def _contract_problems(name: str, bot) -> list[str]:
    """Everything wrong with one bot's answers to the sample chat, or nothing (each answer as the
    platform sends it: router.unpack)."""

    def sent(answer):
        return router.unpack(bot, answer)[0]

    opened = sent(bot.open(PATIENT))
    out = [f"opening from the menu: {p}" for p in _problems(opened)]
    if not opened:
        out.append("opening from the menu says nothing")
    if not isinstance(bot.finished(PATIENT), bool):
        out.append("finished() is not a bool")
    for n, said in enumerate(SAMPLE):
        out += [
            f"reply to {said!r} (message {n}): {p}"
            for p in _problems(sent(bot.handle(PATIENT, said, message_id=f"wamid.contract.{n}")))
        ]
        if not isinstance(bot.finished(PATIENT), bool):
            out.append(f"finished() after message {n} is not a bool")
    again = sent(bot.handle(PATIENT, SAMPLE[-1], message_id=f"wamid.contract.{len(SAMPLE) - 1}"))
    out += [f"a message delivered twice: {p}" for p in _problems(again)]
    out += [f"opening again: {p}" for p in _problems(sent(bot.open(PATIENT)))]
    return [f"{name}: {p}" for p in out]


@pytest.fixture
def every_chatbot(monkeypatch):
    """CHATBOTS lists every chatbot in bots/: a chatbot may ask the platform for its own case numbers."""
    monkeypatch.setenv("CHATBOTS", ",".join(_modules()))
    for kept in (settings.get, programmes.described, programmes.declared):
        kept.cache_clear()
    yield _modules()
    monkeypatch.undo()
    for kept in (settings.get, programmes.described, programmes.declared):
        kept.cache_clear()


def test_every_plugged_in_bot_keeps_the_contract(check, tmp_path, every_chatbot):
    loaded, left_out = plug.load(every_chatbot, tmp_path, platform=PlatformStore(tmp_path / "triage.db"))
    check("every one loads", left_out, [])
    for name, bot in ((one.description.name, one.bot) for one in loaded):
        check(f"{name} answers the sample chat within the contract", _contract_problems(name, bot), [])


def test_the_check_tells_a_bot_that_keeps_the_contract_from_one_that_does_not(check):
    class KeepsIt:
        def handle(self, patient, text=None, *, message_id=None):
            return [shapes.Item("text", "Thank you.")]

        def open(self, patient):
            return [shapes.Item("text", "The first question")]

        def finished(self, patient):
            return False

    class Breaks(KeepsIt):
        def handle(self, patient, text=None, *, message_id=None):
            return [
                shapes.Item("sticker", "hi"),
                shapes.Item("text", " "),
                shapes.Item("voice", "", Path("/no/such.ogg")),
                shapes.Item("choice", "Which?"),
                shapes.Item("choice", "Which?", options=[{"id": "a", "label": "far too long for a list " * 2}]),
            ]

    class Asks(KeepsIt):
        def handle(self, patient, text=None, *, message_id=None):
            return [shapes.Item("choice", "Which?", options=[{"id": "a", "label": "First"}])]

    check("a well-behaved bot passes", _contract_problems("good", KeepsIt()), [])
    check("so does one that asks with buttons", _contract_problems("asks", Asks()), [])
    found = _contract_problems("bad", Breaks())
    wrong = ("kind 'sticker'", "a text with no words", "no file to send", "no options", "fits neither")
    check("a bad one is caught, each problem named", [w for w in wrong if not any(w in p for p in found)], [])
