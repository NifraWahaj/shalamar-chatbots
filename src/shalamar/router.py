"""One WhatsApp number, several chatbots: which one a message goes to.

Every message passes through here before any chatbot (src/shalamar/whatsapp.py calls it inside the
per-family lock, so one number's messages are taken one at a time, in order, and different numbers
in parallel). The rules:

- Sign-up comes first, for every message (src/shalamar/signup.py): registered, its code, the
  language; each chatbot's consent the first time the number uses it.
- With one chatbot loaded there is no menu: every message goes to it. The rest of this applies
  when two or more are loaded.
- A reply the paediatric chatbot is waiting for (a check-in, a medicine reminder) goes to it, and so
  does everything while staff have stopped it for the family or paused it for everyone.
- "menu" written on its own shows the menu at any time. Otherwise the menu shows when a number has
  no chatbot yet, when its last check has reached an outcome, or after 24 hours with no message.
- The menu, its buttons and the words that pick a chatbot come from each chatbot's own description
  (src/shalamar/plug.py), numbered in the order they are loaded (the paediatric chatbot first).
- While the menu waits, a number (or a button) picks a chatbot. A programme the number is not
  registered for is refused with where to register. Picking a chatbot again carries on its
  unfinished check.
- After a pick, messages go to that chatbot until its check reaches an outcome. After a paediatric
  outcome, "thanks" and "I can't get there" still go to it.

Each plugged-in chatbot answers on its own few threads and within its own time limit: one that is
slow or fails gets the family its own "not available" line and staff an alert, and never holds up
the others.

No chatbot is told about the menu, and the menu decides nothing clinical. There is no emergency
check before the menu (the hospital's decision); each chatbot checks for emergencies itself.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as TookTooLong
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from shalamar import chatlog, urdu, voice
from shalamar.conversation import Conversation, Reply
from shalamar.logs import masked
from shalamar.paediatric_description import DESCRIPTION as PAEDIATRIC
from shalamar.paths import ROOT
from shalamar.plug import Description, LeftOut
from shalamar.signup import CONSENT, SignUp

log = logging.getLogger("shalamar.router")

MEDIA = ROOT / "media"
# The paediatric chatbot is still part of this package (handoff plan, steps 3-6): sign-up, its
# check-ins and a family staff stopped go to it by name until then.
PAEDIATRICS = PAEDIATRIC.programme
QUIET = timedelta(hours=24)
THREADS = 2  # per plugged-in chatbot: one that hangs uses up only its own
# WhatsApp's limits: 3 buttons; beyond that one button that opens a list of up to 10 rows. A chatbot
# further down still is picked by its number (every one is numbered in the message).
BUTTONS_MAX = 3
ROWS_MAX = 10
LIST_BUTTON = "Choose"  # the word on the button that opens the list (the children's lists use it too)

MENU = "Shalamar Hospital. What would you like help with? Tap one, or reply with its number."
BACK = "Type menu at any time to come back to this list."
MENU_WORDS = {"menu", "main menu", "مینو"}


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
# Staff alerts (agreed with Nifra, 22 Dec 2026).
BROKEN_ITEM = "A chatbot reply could not be sent to a family: please check their chat"
COULD_NOT_ANSWER = "The chatbot could not answer a family's message: please phone them"
LEFT_OUT = "The {name} chatbot is switched off: it does not fit the platform"
TOO_SLOW = "The {name} chatbot took too long to answer a family: please phone them"


def alert_programmes(store: Any, programmes: Iterable[str], kind: str, title: str, *, key: str, **fields) -> None:
    """One alert for each programme's staff; for administrators alone when no programme is known."""
    named = list(dict.fromkeys(p for p in programmes if p))
    for programme in named:
        store.add_alert(kind, title, key=f"{key}:{programme}", programme=programme, **fields)
    if not named:
        store.add_alert(kind, title, key=f"{key}:", programme="", for_role="admin", **fields)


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


def _number(i: int, language: str | None) -> str:
    return str(i).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) if language == "ur" else str(i)


def spoken_menu(described: Sequence[Description]) -> str | None:
    """The menu of these chatbots as its Urdu voice note reads it (tools/make_audio.py records it as
    voice.menu), or None while any of its Urdu is not agreed."""
    said = [urdu.say(MENU, "ur"), *(urdu.say(d.menu_line, "ur") for d in described), urdu.say(BACK, "ur")]
    english = [MENU, *(d.menu_line for d in described), BACK]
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
        plugged: Sequence[tuple[Description, Bot]] = (),
        *,
        left_out: Sequence[LeftOut] = (),
        channel: str,
        paediatrics: Callable[[dict], None],
        paediatric_replies: Callable[[str, list[Reply]], None],
        send: Callable[[str, dict], object],
        upload: Callable[[Path], str | None],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`plugged`: the chatbots loaded beside the paediatric one, each with its description
        (plug.load); `left_out`: those that could not be, of which staff are told. `paediatrics`
        hands a WhatsApp message to the paediatric chatbot as before; `paediatric_replies` sends its
        replies; `send` sends one WhatsApp message body; `upload` gives Meta's id for a voice note or
        video file."""
        self.conv, self.store, self.channel = conv, conv.store, channel
        self._paediatrics, self._paediatric_replies = paediatrics, paediatric_replies
        self._send, self._upload, self._now = send, upload, now
        self.described: dict[str, Description] = {PAEDIATRICS: PAEDIATRIC}
        self.bots: dict[str, Bot] = {}
        for d, bot in plugged:
            self.described[d.programme] = d
            self.bots[d.programme] = bot
        self._threads = {
            name: ThreadPoolExecutor(max_workers=THREADS, thread_name_prefix=f"bot-{name}") for name in self.bots
        }
        for gone in left_out:
            self._left_out(gone)
        self.signup = SignUp(self.store, self.described, self._hooks, require_enrolment=conv.require_enrolment)
        # The chatbot each number's message is being handed to, for the staff alert if it fails
        # (whatsapp._could_not_answer); set as a message is routed.
        self.answering: dict[str, str] = {}

    def _hooks(self, programme: str) -> Any:
        """What answers a chatbot's sign-up hooks (src/shalamar/signup.py)."""
        return self.conv if programme == PAEDIATRICS else self.bots.get(programme)

    def _left_out(self, gone: LeftOut) -> None:
        name = gone.description.name if gone.description else gone.module
        alert_programmes(
            self.store,
            [gone.description.programme] if gone.description else [],
            "bot_left_out",
            LEFT_OUT.format(name=name),
            level="bad",
            detail=gone.problem,
            key=f"bot_left_out:{gone.module}:{gone.problem}",
        )

    def unavailable_line(self, sender: str) -> str:
        """What a family is told when their message could not be answered: the "not available" line
        of the chatbot it was handed to (the paediatric chatbot's before it reached one)."""
        return self.described.get(self.answering.get(sender) or PAEDIATRICS, PAEDIATRIC).unavailable_line

    def working_on(self, sender: str) -> str | None:
        """The chatbot this number's latest message was handed to, or None if it had not got that
        far (the menu, or before routing)."""
        return self.answering.get(sender)

    # ------------------------------------------------------------------
    def handle(self, message: dict, text: str | None) -> None:
        sender = message.get("from", "")
        self.answering.pop(sender, None)
        if (replies := self.signup.gate(self.channel, sender, text, chatlog.unread(message))) is not None:
            self._paediatric_replies(sender, replies)
            self._after_sign_up(sender)
            return
        asking = self.store.signup_asking(sender) or ""
        if asking.startswith(CONSENT) and (waiting := asking[len(CONSENT) :]) in self.described:
            # The answer to a chatbot's consent: on to that chatbot, which asks for it.
            self._to_bot(sender, waiting, message, text)
            return
        if len(loaded := self._available()) == 1:
            # One chatbot: no menu, everything goes to it.
            (only,) = loaded
            self._to_bot(sender, only, message, text)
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
            pick = next((bot for bot, words in self._picks().items() if said in words), None)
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
    def _after_sign_up(self, sender: str) -> None:
        """A number that has just signed up carries on with the chatbot it signed up for."""
        if self.store.route(sender) is not None:
            return
        mine = self._programmes(sender)
        done = [p for p in self._available() if p in mine and self.signup.signed_up(sender, p)]
        if done:
            self._save(sender, done[0], menu=False, finished=False)

    def _signing(self, sender: str, bot: str, text: str | None, what: str = "") -> bool:
        """This chatbot's consent still to be given (or the language): asked or answered here, and
        True. A plugged-in chatbot is opened once it is given."""
        replies = self.signup.pending(self.channel, sender, text, bot, what)
        if replies is None:
            return False
        self._paediatric_replies(sender, replies)
        if bot != PAEDIATRICS and self.signup.signed_up(sender, bot):
            self._plugged(sender, bot, self.bots[bot].open, sender)
        else:
            self._save(sender, bot, menu=False, finished=False)
        return True

    def _available(self) -> list[str]:
        """The paediatric chatbot (this package) and the ones plugged in, in their order."""
        return list(self.described)

    def _picks(self) -> dict[str, set[str]]:
        """What picks each chatbot while the menu waits: its number (in either script), its button
        and its own pick words."""
        return {
            p: {_number(i, None), _number(i, "ur"), f"menu:{p}", _tidy(d.button), *(_tidy(w) for w in d.pick_words)}
            for i, (p, d) in enumerate(self.described.items(), 1)
        }

    def _programmes(self, sender: str) -> set[str]:
        return set(self._available()) if not self.conv.require_enrolment else self.store.programmes(sender)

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
        shown = list(self.described.values())
        lines = [_say(MENU, language), *(f"{i}. {_say(d.menu_line, language)}" for i, d in enumerate(shown, 1))]
        body = "\n".join([*lines, "", _say(BACK, language)])
        self._send(sender, {"type": "interactive", "interactive": self._choices(shown, body, language)})
        self.store.audit("menu_shown", channel=self.channel, sender_id=sender)

    @staticmethod
    def _choices(shown: list[Description], body: str, language: str | None) -> dict:
        """The menu's taps: a button each for up to 3 chatbots, else a list of up to 10."""
        said = language or "en"
        if len(shown) <= BUTTONS_MAX:
            buttons = [
                {"type": "reply", "reply": {"id": f"menu:{d.programme}", "title": urdu.say(d.button, said)[:20]}}
                for d in shown
            ]
            return {"type": "button", "body": {"text": body}, "action": {"buttons": buttons}}
        rows = [
            {
                "id": f"menu:{d.programme}",
                "title": urdu.say(d.button, said)[:24],
                "description": urdu.say(d.menu_line, said)[:72],
            }
            for d in shown[:ROWS_MAX]
        ]
        return {
            "type": "list",
            "body": {"text": body},
            "action": {"button": urdu.say(LIST_BUTTON, said)[:20], "sections": [{"rows": rows}]},
        }

    def _pick(self, sender: str, bot: str) -> None:
        if bot not in self._available() or bot not in self._programmes(sender):
            line = self.described[bot].register_line
            self._send(sender, {"type": "text", "text": {"body": _say(line, self.store.family_language(sender))}})
            self.store.audit("programme_not_registered", channel=self.channel, sender_id=sender, detail=bot)
            return
        self.store.audit("menu_choice", channel=self.channel, sender_id=sender, detail=bot)
        self.answering[sender] = bot
        if self._signing(sender, bot, None):
            return
        if bot == PAEDIATRICS:
            self._paediatric_replies(sender, self.conv.carry_on(self.channel, sender))
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        else:
            self._plugged(sender, bot, self.bots[bot].open, sender)

    def _to_bot(self, sender: str, bot: str, message: dict, text: str | None) -> None:
        self.answering[sender] = bot
        if self._signing(sender, bot, text, chatlog.unread(message)):
            return
        if bot == PAEDIATRICS:
            self._paediatrics(message)
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        else:
            self._plugged(sender, bot, self.bots[bot].handle, sender, text or "", message_id=message.get("id"))

    def _plugged(self, sender: str, bot: str, call: Callable[..., list], *args, **kwargs) -> None:
        """A plugged-in chatbot's answer, on its own threads and within its time limit, sent; then
        where the number stands. Slow or failing: the family gets its "not available" line and
        staff are alerted; a late answer is never sent."""
        d, pool = self.described[bot], self._threads[bot]
        waiting: Future[Any] | None = None
        try:
            waiting = pool.submit(call, *args, **kwargs)
            items = waiting.result(timeout=d.time_limit)
            waiting = pool.submit(self.bots[bot].finished, sender)
            finished = bool(waiting.result(timeout=d.time_limit))
        except TookTooLong:
            # Not yet started (its threads all busy): it never runs, so the chatbot is not given a
            # message the family was told could not be answered.
            if waiting is not None:
                waiting.cancel()
            log.error("a chatbot took too long", extra={"family": masked(sender), "bot": bot, "seconds": d.time_limit})
            self._failed(sender, d, "bot_slow", TOO_SLOW.format(name=d.name))
            return
        except Exception:  # whatever the chatbot raises: the family is answered, the others carry on
            log.exception("a chatbot could not answer", extra={"family": masked(sender), "bot": bot})
            self._failed(sender, d, "error", COULD_NOT_ANSWER)
            return
        self._items(sender, bot, items)
        self._save(sender, bot, menu=False, finished=finished)

    def _failed(self, sender: str, d: Description, kind: str, title: str) -> None:
        alert_programmes(
            self.store,
            [d.programme],
            kind,
            title,
            level="bad",
            sender_id=sender,
            key=f"{kind}:{sender}:{self._now():%Y-%m-%dT%H}",
        )
        self._send(sender, {"type": "text", "text": {"body": d.unavailable_line}})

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
                    detail=f"{self.described[bot].name} chatbot: {problem}",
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
