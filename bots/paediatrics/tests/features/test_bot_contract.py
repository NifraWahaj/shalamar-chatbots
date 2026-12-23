"""Every chatbot plugged into the shared number keeps the contract the router relies on
(src/shalamar/router.py: `Bot` and `Item`).

    uv run pytest tests/features/test_bot_contract.py

The bots are taken from the router the WhatsApp service builds (whatsapp.make_router), so a bot
added there is checked here without changing this file. Each is taken through a short sample chat:
opened from the menu, a greeting, a few answers, a new check. Every message it returns must be one
the router can send: a text with words, or a voice note or video with a file that exists.
"""

from pathlib import Path

from shalamar import router, whatsapp
from shalamar.store import PlatformStore

KINDS = {"text", "voice", "video"}
PATIENT = "923009990077"
# A short chat any bot can be given: it need not understand it, only answer within the contract.
SAMPLE = ["hi", "1", "1", "2", "not sure", "1", "new check", "1"]


def _bots(tmp_path: Path) -> dict:
    return whatsapp.make_router(PlatformStore(tmp_path / "triage.db")).bots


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


def test_every_plugged_in_bot_keeps_the_contract(check, tmp_path):
    """None is plugged in beside the paediatric chatbot today; each one plugged in is checked."""
    for name, bot in _bots(tmp_path).items():
        check(f"{name} answers the sample chat within the contract", _contract_problems(name, bot), [])


def test_the_check_tells_a_bot_that_keeps_the_contract_from_one_that_does_not(check):
    from test_router import FakeBot, Item

    class Breaks(FakeBot):
        def handle(self, patient, text=None, *, message_id=None):
            return [Item("sticker", "hi"), Item("text", " "), Item("voice", "", Path("/no/such.ogg"))]

    check("a well-behaved bot passes", _contract_problems("good", FakeBot()), [])
    found = _contract_problems("bad", Breaks())
    check(
        "a bad one is caught: unknown kind, no words, no file",
        [any(word in p for p in found) for word in ("kind 'sticker'", "a text with no words", "a voice with no file")],
        [True, True, True],
    )
