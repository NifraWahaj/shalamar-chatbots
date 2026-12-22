"""One WhatsApp number, several chatbots: which one a message goes to.

Every message passes through here before any chatbot (src/shalamar/whatsapp.py calls it inside the
per-family lock, so one number's messages are taken one at a time, in order, and different numbers
in parallel). The rules:

- A number that is not registered, or has not finished its code, consent and language, goes to the
  paediatric chatbot, which answers those steps today (they move to the platform later).
- A reply the paediatric chatbot is waiting for (a check-in, a medicine reminder) goes to it, and so
  does everything while staff have stopped it for the family or paused it for everyone.
- "menu" written on its own shows the menu at any time. Otherwise the menu shows when a number has
  no chatbot yet, when its last check has reached an outcome, or after 24 hours with no message.
- While the menu waits, 1 or 2 (or a button) picks a chatbot. A programme the number is not
  registered for is refused with where to register. Picking a chatbot again carries on its
  unfinished check.
- After a pick, messages go to that chatbot until its check reaches an outcome. After a paediatric
  outcome, "thanks" and "I can't get there" still go to it.

No chatbot is told about the menu, and the menu decides nothing clinical. There is no emergency
check before the menu (the hospital's decision); each chatbot checks for emergencies itself.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from shalamar import access as acc
from shalamar import programmes, urdu, voice
from shalamar.conversation import Conversation, Reply
from shalamar.logs import masked
from shalamar.paths import ROOT

log = logging.getLogger("shalamar.router")

MEDIA = ROOT / "media"
PAEDIATRICS, DIABETES = "paediatrics", "diabetes"
QUIET = timedelta(hours=24)

MENU = "Shalamar Hospital. What would you like help with? Tap one, or reply 1 or 2."
OPTIONS = {PAEDIATRICS: "Child's illness (2 months to 5 years)", DIABETES: "Diabetes"}
BUTTONS = {PAEDIATRICS: "Child's illness", DIABETES: "Diabetes"}
BACK = "Type menu at any time to come back to this list."
REGISTER = {
    PAEDIATRICS: "Please register at Shalamar's paediatrics desk first.",
    DIABETES: "Please register at Shalamar's diabetes desk first.",
}
MENU_WORDS = {"menu", "main menu", "مینو"}
PICKS = {
    PAEDIATRICS: {"1", "۱", f"menu:{PAEDIATRICS}", "child", "child's illness"},
    DIABETES: {"2", "۲", f"menu:{DIABETES}", "diabetes", "sugar"},
}


class Item(Protocol):
    """One outgoing message from a chatbot that is not this package's (bots/*/adapter.py)."""

    kind: str
    text: str
    file: Path | None


class Bot(Protocol):
    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> list: ...
    def open(self, patient: str) -> list: ...
    def finished(self, patient: str) -> bool: ...


KINDS = {"text", "voice", "video"}
BROKEN_ITEM = "A chatbot reply could not be sent to a family: please check their chat"
PATIENT_ARG = "923000000000"  # only for check_bots to try each method's arguments


def check_bots(bots: Mapping[str, object]) -> None:
    """Refuse to start with a chatbot that does not fit `Bot`, rather than fail on a family's
    message: each is named for a programme on the menu and has handle, open and finished taking
    the router's arguments."""
    calls = {
        "handle": ((PATIENT_ARG, "text"), {"message_id": None}),
        "open": ((PATIENT_ARG,), {}),
        "finished": ((PATIENT_ARG,), {}),
    }
    for name, bot in bots.items():
        if name == PAEDIATRICS or name not in OPTIONS or name not in REGISTER:
            raise TypeError(f"chatbot {name!r} is not a programme on the menu ({', '.join(sorted(OPTIONS))})")
        for method, (args, kwargs) in calls.items():
            call = getattr(bot, method, None)
            if not callable(call):
                raise TypeError(f"the {name} chatbot has no {method}()")
            try:
                inspect.signature(call).bind(*args, **kwargs)
            except TypeError as exc:
                raise TypeError(f"the {name} chatbot's {method}() does not take the router's arguments: {exc}") from exc
            except ValueError:
                continue  # no signature to read (a builtin): left to the contract test


def item_problem(item: object) -> str | None:
    """Why the router cannot send this message from a chatbot, or None if it can."""
    kind, text, file = getattr(item, "kind", None), getattr(item, "text", None), getattr(item, "file", None)
    if kind not in KINDS:
        return f"kind {kind!r} is not one of {', '.join(sorted(KINDS))}"
    if not isinstance(text, str):
        return f"text is {type(text).__name__}, not words"
    if kind == "text" and not text.strip():
        return "a text with no words"
    if kind != "text" and not (isinstance(file, Path) and file.is_file()):
        return f"a {'voice note' if kind == 'voice' else kind} with no file to send"
    return None


def spoken_menu() -> str | None:
    """The menu as its Urdu voice note reads it (tools/make_audio.py records it as voice.menu), or
    None while any of its Urdu is not agreed."""
    said = [urdu.say(MENU, "ur"), *(urdu.say(OPTIONS[b], "ur") for b in OPTIONS), urdu.say(BACK, "ur")]
    english = [MENU, *(OPTIONS[b] for b in OPTIONS), BACK]
    if any(u == e for u, e in zip(said, english, strict=True)):
        return None
    return "\n".join([said[0], *(f"{i}. {line}" for i, line in enumerate(said[1:-1], 1)), said[-1]])


def _tidy(text: str | None) -> str:
    return " ".join((text or "").strip().lower().replace("’", "'").split()).strip("!.?,")


def _say(text: str, language: str | None) -> str:
    """In the family's language; before they have chosen one, in English and Urdu. Urdu that is not
    agreed yet stays in English (urdu.say)."""
    if language:
        return urdu.say(text, language)
    in_urdu = urdu.say(text, "ur")
    return text if in_urdu == text else f"{text}\n{in_urdu}"


class Router:
    def __init__(
        self,
        conv: Conversation,
        bots: dict[str, Bot],
        *,
        channel: str,
        paediatrics: Callable[[dict], None],
        paediatric_replies: Callable[[str, list[Reply]], None],
        send: Callable[[str, dict], object],
        upload: Callable[[Path], str | None],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`paediatrics` hands a WhatsApp message to the paediatric chatbot as before;
        `paediatric_replies` sends its replies; `send` sends one WhatsApp message body; `upload`
        gives Meta's id for a voice note or video file."""
        self.conv, self.store, self.bots, self.channel = conv, conv.store, bots, channel
        self._paediatrics, self._paediatric_replies = paediatrics, paediatric_replies
        self._send, self._upload, self._now = send, upload, now
        check_bots(bots)
        # The chatbot each number's message is being handed to, for the staff alert if it fails
        # (whatsapp._could_not_answer); set as a message is routed.
        self.answering: dict[str, str] = {}

    def working_on(self, sender: str) -> str | None:
        """The chatbot this number's latest message was handed to, or None if it had not got that
        far (the menu, or before routing)."""
        return self.answering.get(sender)

    # ------------------------------------------------------------------
    def handle(self, message: dict, text: str | None) -> None:
        sender = message.get("from", "")
        self.answering.pop(sender, None)
        if not self._ready(sender):
            # Registration, code, consent, language: the paediatric chatbot answers these today.
            self.answering[sender] = PAEDIATRICS
            self._paediatrics(message)
            if self._ready(sender) and PAEDIATRICS in self._programmes(sender):
                self._save(sender, PAEDIATRICS, menu=False, finished=False)
            elif self._ready(sender):
                self._menu(sender)
            return
        if self.conv.awaits_reply(self.channel, sender):
            self.answering[sender] = PAEDIATRICS
            self._paediatrics(message)
            self._save(sender, PAEDIATRICS, menu=False, finished=self._paediatrics_done(sender))
            return
        said = _tidy(text)
        if said in MENU_WORDS:
            self._menu(sender)
            return
        route = self.store.route(sender)
        if route and route["menu_open"]:
            pick = next((bot for bot, words in PICKS.items() if said in words), None)
            if pick is None:
                self._menu(sender)
            else:
                self._pick(sender, pick)
            return
        if route is None:
            self._menu(sender)
            return
        bot = route["bot"] if route["bot"] in self._available() else None
        recent = self._now() - datetime.fromisoformat(route["last_at"]) < QUIET
        if bot and recent and not route["finished"]:
            self._to_bot(sender, bot, message, text)
        elif bot == PAEDIATRICS and recent and self.conv.follows_outcome(self.channel, sender, text or ""):
            self._to_bot(sender, PAEDIATRICS, message, text)
        else:
            self._menu(sender)

    # ------------------------------------------------------------------
    def _ready(self, sender: str) -> bool:
        if not self.conv.require_enrolment:
            return True
        record = self.store.enrolment(sender)
        return (
            acc.state_of(record) == acc.ACTIVE
            and (record or {}).get("consent") == "agreed"
            and self.store.family_language(sender) is not None
        )

    def _available(self) -> set[str]:
        """The paediatric chatbot (this package) and the ones plugged in."""
        return {PAEDIATRICS, *self.bots}

    def _programmes(self, sender: str) -> set[str]:
        return self._available() if not self.conv.require_enrolment else self.store.programmes(sender)

    def _save(self, sender: str, bot: str | None, *, menu: bool, finished: bool) -> None:
        self.store.save_route(sender, bot=bot, menu_open=menu, finished=finished, at=self._now().isoformat())

    def _paediatrics_done(self, sender: str) -> bool:
        state = self.store.get_conversation(self.channel, sender)
        return state is not None and state["stage"] == "done"

    def _menu(self, sender: str) -> None:
        route = self.store.route(sender)
        self._save(sender, route["bot"] if route else None, menu=True, finished=bool(route and route["finished"]))
        language = self.store.family_language(sender)
        # Read aloud for a family that has the Urdu voice notes on, before the words (as the
        # questions are).
        note = voice.recording("voice.menu", "ur")
        if language == "ur" and note and self.conv._reads_aloud(sender) and (media := self._upload(MEDIA / note)):
            self._send(sender, {"type": "audio", "audio": {"id": media}})
        lines = [_say(MENU, language), *(f"{i}. {_say(OPTIONS[b], language)}" for i, b in enumerate(OPTIONS, 1))]
        body = "\n".join([*lines, "", _say(BACK, language)])
        buttons = [
            {"type": "reply", "reply": {"id": f"menu:{b}", "title": urdu.say(BUTTONS[b], language or "en")[:20]}}
            for b in OPTIONS
            if b in self._available()
        ]
        self._send(
            sender,
            {
                "type": "interactive",
                "interactive": {"type": "button", "body": {"text": body}, "action": {"buttons": buttons}},
            },
        )
        self.store.audit("menu_shown", channel=self.channel, sender_id=sender)

    def _pick(self, sender: str, bot: str) -> None:
        if bot not in self._available() or bot not in self._programmes(sender):
            self._send(
                sender, {"type": "text", "text": {"body": _say(REGISTER[bot], self.store.family_language(sender))}}
            )
            self.store.audit("programme_not_registered", channel=self.channel, sender_id=sender, detail=bot)
            return
        self.store.audit("menu_choice", channel=self.channel, sender_id=sender, detail=bot)
        self.answering[sender] = bot
        if bot == PAEDIATRICS:
            self._paediatric_replies(sender, self.conv.carry_on(self.channel, sender))
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        else:
            self._items(sender, bot, self.bots[bot].open(sender))
            self._save(sender, bot, menu=False, finished=self.bots[bot].finished(sender))
            self._alert(sender, bot)

    def _to_bot(self, sender: str, bot: str, message: dict, text: str | None) -> None:
        self.answering[sender] = bot
        if bot == PAEDIATRICS:
            self._paediatrics(message)
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        else:
            self._items(sender, bot, self.bots[bot].handle(sender, text or "", message_id=message.get("id")))
            self._save(sender, bot, menu=False, finished=self.bots[bot].finished(sender))
            self._alert(sender, bot)

    def _alert(self, sender: str, bot: str) -> None:
        """Staff are alerted when a diabetes check reaches Tier 3 or Tier 2-URGENT
        (src/shalamar/programmes.py); the diabetes chatbot raises no alerts itself."""
        if bot != DIABETES or not hasattr(self.store, "case_numbers"):
            return
        found = programmes.records(self.store)
        if found is not None:
            programmes.diabetes_alert(self.store, found.latest(sender))

    def _items(self, sender: str, bot: str, items: list) -> None:
        """A chatbot's messages in its order; a voice note or video that cannot be uploaded is left
        out, never the words. A message the router cannot send at all (an unknown kind, no words, a
        voice note with no file) is logged and staff of that programme are alerted, never dropped
        unnoticed."""
        for item in items:
            if problem := item_problem(item):
                log.error(
                    "a chatbot reply could not be sent",
                    extra={"family": masked(sender), "bot": bot, "problem": problem},
                )
                self.store.add_alert(
                    "bad_reply",
                    BROKEN_ITEM,
                    level="bad",
                    detail=f"{programmes.NAMES.get(bot, bot)} chatbot: {problem}",
                    sender_id=sender,
                    programme=bot,
                )
                continue
            if item.kind == "text":
                self._send(sender, {"type": "text", "text": {"body": item.text}})
            elif item.file is not None and (media := self._upload(item.file)):
                if item.kind == "voice":
                    self._send(sender, {"type": "audio", "audio": {"id": media}})
                elif item.kind == "video":
                    self._send(sender, {"type": "video", "video": {"id": media, "caption": item.text}})
