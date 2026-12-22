"""Every chatbot plugged into the shared number keeps the contract the router relies on
(src/shalamar/router.py: `Bot` and `Item`).

    uv run pytest tests/features/test_bot_contract.py

The bots are taken from the router the WhatsApp service builds (whatsapp.make_router), so a bot
added there is checked here without changing this file. Each is taken through a short sample chat:
opened from the menu, a greeting, a few answers, a new check. Every message it returns must be one
the router can send: a text with words, or a voice note or video with a file that exists.
"""

import tempfile
from pathlib import Path

import pytest

from shalamar import web, whatsapp

KINDS = {"text", "voice", "video"}
PATIENT = "923009990077"
# A short chat any bot can be given: it need not understand it, only answer within the contract.
SAMPLE = ["hi", "1", "1", "2", "not sure", "1", "new check", "1"]


def _bots(tmp_path: Path) -> dict:
    conv = web.make_conversation(tmp_path / "triage.db")
    return whatsapp.make_router(conv).bots


def _problems(items) -> list[str]:
    out = []
    if not isinstance(items, list):
        return [f"returned {type(items).__name__}, not a list"]
    for i, item in enumerate(items):
        kind, text, file = getattr(item, "kind", None), getattr(item, "text", None), getattr(item, "file", "missing")
        if kind not in KINDS:
            out.append(f"item {i}: kind {kind!r} is not one of {sorted(KINDS)}")
        if not isinstance(text, str):
            out.append(f"item {i}: text is {type(text).__name__}, not str")
        if file != "missing" and file is not None and not isinstance(file, Path):
            out.append(f"item {i}: file is {type(file).__name__}, not a Path or None")
        if kind == "text" and not (text or "").strip():
            out.append(f"item {i}: a text with no words")
        if kind in ("voice", "video") and not (isinstance(file, Path) and file.is_file()):
            out.append(f"item {i}: a {kind} with no file to send ({file})")
    return out


def _names() -> list[str]:
    """The plugged-in bots' names, read once when the tests are collected."""
    return sorted(_bots(Path(tempfile.mkdtemp())))


def test_every_bot_is_checked(tmp_path):
    assert _bots(tmp_path), "the router has no plugged-in bots: nothing would be checked"


@pytest.mark.parametrize("name", _names())
def test_a_bot_answers_a_sample_chat_within_the_contract(check, tmp_path, name):
    bot = _bots(tmp_path)[name]
    opened = bot.open(PATIENT)
    check(f"{name}: opening from the menu", _problems(opened), [])
    check(f"{name}: opening says something", bool(opened), True)
    check(f"{name}: finished() is a bool", isinstance(bot.finished(PATIENT), bool), True)
    for n, said in enumerate(SAMPLE):
        out = bot.handle(PATIENT, said, message_id=f"wamid.contract.{n}")
        check(f"{name}: reply to {said!r} (message {n})", _problems(out), [])
        check(f"{name}: finished() after message {n}", isinstance(bot.finished(PATIENT), bool), True)
    again = bot.handle(PATIENT, SAMPLE[-1], message_id=f"wamid.contract.{len(SAMPLE) - 1}")
    check(f"{name}: a message delivered twice is answered within the contract", _problems(again), [])
    check(f"{name}: opening again", _problems(bot.open(PATIENT)), [])
