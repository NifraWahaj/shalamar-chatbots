"""One WhatsApp number, several chatbots: which one a message goes to.

Every message passes through here before any chatbot (src/shalamar/whatsapp.py calls it inside the
per-family lock, so one number's messages are taken one at a time, in order, and different numbers
in parallel). The rules:

- Sign-up comes first, for every message (src/shalamar/signup.py): registered, its code, the
  language; each chatbot's consent the first time the number uses it.
- With one chatbot loaded there is no menu: every message goes to it. The rest of this applies
  when two or more are loaded.
- While staff have a family (its chatbot stopped or paused, or a doctor talking with them), what they
  write is kept for staff and the chatbot is not given it: the family is told that it is not available,
  in that chatbot's words, or that the doctor has their message (`_staff_have_it`). A stop or a pause
  is each chatbot's own: "menu" still leads to another the family may use.
- "voice off" or "voice on", written on its own, is the platform's, whichever chatbot is open.
- A reply a chatbot is waiting for whatever the menu says (its optional `awaits_reply`: a check-in)
  goes to it; the first that waits, in their order. An answer to a medicine reminder is recorded
  before any of this, whichever chatbot the family is talking to.
- "menu" written on its own shows the menu at any time. Otherwise the menu shows when a number has
  no chatbot yet, when its last check has reached an outcome, or after 24 hours with no message.
- The menu, its buttons and the words that pick a chatbot come from each chatbot's own description
  (src/shalamar/plug.py), numbered in the order they are loaded.
- While the menu waits, a number (or a button) picks a chatbot. A programme the number is not
  registered for is refused with where to register. Picking a chatbot again carries on its
  unfinished check (`open`).
- After a pick, messages go to that chatbot until its check reaches an outcome. After an outcome,
  what the chatbot still takes (its optional `follows_outcome`: "thanks") goes to it.

Each chatbot answers on its own few threads and within its own time limit: one that is slow or
fails gets the family the platform's "not available" line and staff an alert, and never holds up
the others.

Every chatbot's answer is a list of plug items (src/shalamar/items.py), which the router sends;
sign-up's `Reply` objects are made into items in the layout of the chatbot they are about (its
optional `reply_items`). A choice that had to go as numbered text is remembered for that number:
its next message, if it is one of those numbers, is taken as a tap on that option.

No chatbot is told about the menu, and the menu decides nothing clinical. Before all of this, what a
family types is read for the emergency words every chatbot shares (src/shalamar/emergencies.py):
the family gets an emergency reply and staff an alert, whichever chatbot is open (`_emergency`). Each
chatbot still checks for its own emergencies itself. A chatbot that is off for the family (stopped,
paused, or waiting for its code) gives only its standard reply, an emergency's words included:
that reply says what to do in one.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TookTooLong
from contextlib import AbstractContextManager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple, Protocol
from zoneinfo import ZoneInfo

from shalamar import access as acc
from shalamar import (
    chatlog,
    emergencies,
    languages,
    lines,
    medicine,
    oggjoin,
    settings,
    staff_actions,
    translation,
    voice,
)
from shalamar.bot_states import ANSWER, BotStates
from shalamar.bot_states import ROUND as ROUNDS
from shalamar.items import REPLY, Item, from_json, render, split_tap, to_json, words_of
from shalamar.logs import masked
from shalamar.media import find as find_media
from shalamar.paths import ROOT
from shalamar.plug import Answer, Calls, Description, Exchange, LeftOut, Loaded
from shalamar.replies import Reply
from shalamar.reply_items import to_items
from shalamar.signup import CONSENT, VOICE, WORDS, Said, SignUp
from shalamar.store.one_save import Save, urgent
from shalamar.typed import wants_voice

_catalogue = lines.lookup(ROOT / "languages")

log = logging.getLogger("shalamar.router")

QUIET = timedelta(hours=24)
ROUND = 30.0  # seconds between a chatbot's scheduled rounds (Bot.due)
ROUND_SLOW = 300.0  # a round taking longer than this is alerted
ROUND_FAILS = 3  # rounds failing one after another before staff are told: one alone is tried again
OWN_LIMIT = 20.0  # seconds for sign-up, or an answer to a reminder, a chatbot's hooks included
OWN_THREADS = 8  # for those, so a chatbot whose hook hangs never holds a save open for good
THREADS = 2  # per plugged-in chatbot: one that hangs uses up only its own
# WhatsApp's limits: 3 buttons; beyond that one button that opens a list of up to 10 rows. A chatbot
# further down still is picked by its number (every one is numbered in the message).
BUTTONS_MAX = 3
ROWS_MAX = 10
LIST_BUTTON = _catalogue(
    "choice.list_button"
)  # the word on the button that opens the list (a chatbot's own lists may use it too)

MENU = _catalogue("menu.question")
BACK = _catalogue("menu.back")
MENU_WORDS = {"menu", "main menu", "مینو"}


class Bot(Protocol):
    """A chatbot on the shared number. Its answers are lists of plug items (src/shalamar/items.py),
    or a `plug.Answer`: its items, or the platform's `Reply` objects in its `reply_items` layout,
    with the exchanges to keep in the conversation log (`plug.Exchange`). Given none, the platform
    keeps what came in and the answer, under its `case_of`. Its scheduled round keeps what it says
    through `Outbox.keep`.

    Optional hooks, each used only if it has it:
    - `tap_state(patient) -> str`, the state its question is in, and `stale_tap(patient) -> list`,
      its answer to a tap on an earlier question's button (items.py);
    - `unreadable(patient, what) -> list`: a message it cannot open, `what` it was ("sent a voice
      note"); without it, `handle(patient, "")`;
    - `awaits_reply(patient) -> bool`: it is waiting on this family whatever the menu says;
    - `follows_outcome(patient, text) -> bool`: a message after its outcome that is still its own;
    - `case_of(patient) -> str | None`: the case the family is on, for an alert about them;
    - `emergency(channel, number, text) -> list[Reply] | None`: its emergency reply alone, its staff
      alerted, if these words are an emergency; else None, with nothing said or recorded. Never asked
      while the chatbot is off for the family (stopped, paused, or waiting for its code);
    - `reply_items(replies) -> list`: sign-up's `Reply` objects about it, in its layout;
    - `yes_or_no(text) -> bool | None`: these typed words as a yes or a no in its own reading, for one
      typed to its latest medicine reminder rather than tapped; None for neither. Without it, only the
      buttons and their words answer a reminder;
    - `due(now, outbox) -> list[str]`: its scheduled round (check-ins; the platform sends its medicine
      reminders, src/shalamar/medicine.py), run by the
      platform every ROUND seconds on a thread of its own, sending through `outbox` (`Outbox`);
      what it did, for the log;
    - `alerts(patient) -> list` (src/shalamar/cases.py) and sign-up's hooks (src/shalamar/signup.py);
    - `forget(phones: list[str]) -> None`: remove everything it keeps of its own about a family that
      staff removed (src/shalamar/numbers.py); the platform has already removed its own records.
      A chatbot whose store holds its records with the platform's (`make(data_dir, platform)`)
      can register with the platform's store instead.
    """

    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> list: ...
    def open(self, patient: str) -> list: ...
    def finished(self, patient: str) -> bool: ...


# Staff alerts.
BROKEN_ITEM = "A chatbot reply could not be sent to a family: please check their chat"
COULD_NOT_ANSWER = "The chatbot could not answer a family's message: please phone them"
LEFT_OUT = "The {name} chatbot is switched off: it does not fit the platform"
TOO_SLOW = "The {name} chatbot took too long to answer a family: please phone them"
PAUSED_WRITING = "A family wrote while the chatbot was paused"
STOPPED_WRITING = "A stopped family is still writing"
DOCTOR_REPLY = "The family replied to {by}"
SENT_LATE = "The service stopped before a reply was sent. It has been sent now: please check their chat"
NEVER_SENT = "The service stopped before a reply was sent, and it can no longer be sent: please phone them"
ROUND_TOO_SLOW = "The {name} chatbot's check-ins and reminders took over 5 minutes: some may be late"
ROUND_FAILED = "The {name} chatbot's check-ins and reminders are failing: families may not get them"
# What the family is told then (knowledge/platform.yaml; agreed 23 Dec 2026).
NOT_AVAILABLE = WORDS["not_available"]
SENT_TO_STAFF = WORDS["doctor_chat"]["sent"]
# A shared emergency, typed at any point (src/shalamar/emergencies.py): the platform's own reply and
# the hospital's place, and how long a chatbot has to give its own reply instead.
EMERGENCY = WORDS["emergency"]
EMERGENCY_ALERT = "The family sent an emergency message: phone them now"
EMERGENCY_WAIT = 3.0


def alert_programmes(store: Any, programmes: Iterable[str], kind: str, title: str, *, key: str, **fields) -> None:
    """One alert for each programme's staff. With no programme known: about a number, for registry staff,
    who can phone it; otherwise for administrators."""
    named = list(dict.fromkeys(p for p in programmes if p))
    for programme in named:
        store.add_alert(kind, title, key=f"{key}:{programme}", programme=programme, **fields)
    if not named:
        for_role = "registry" if fields.get("sender_id") else "admin"
        store.add_alert(kind, title, key=f"{key}:", programme="", for_role=for_role, **fields)


def _number(i: int, language: str | None) -> str:
    """A menu's number, in the language's own digits where it has them."""
    digits = languages.about(language).get("digits")
    return str(i).translate(str.maketrans("0123456789", digits)) if digits else str(i)


def spoken_menu(described: Sequence[Description], language: str) -> str | None:
    """The menu of these chatbots as its voice note in this language reads it (tools/make_audio.py
    records it as voice.menu), or None while any of it is not agreed there."""
    said = [translation.say(MENU, language), *(translation.say(d.menu_line, language) for d in described),
            translation.say(BACK, language)]  # fmt: skip
    english = [MENU, *(d.menu_line for d in described), BACK]
    if any(u == e for u, e in zip(said, english, strict=True)):
        return None
    return "\n".join([said[0], *(f"{i}. {line}" for i, line in enumerate(said[1:-1], 1)), said[-1]])


def _tidy(text: str | None) -> str:
    return " ".join((text or "").strip().lower().replace("’", "'").split()).strip("!.?,")


def _say(text: str, language: str | None) -> str:
    """In the family's language; before they have chosen one, in every language where all of it
    is agreed (translation.in_every_language)."""
    return translation.say(text, language) if language else translation.in_every_language(text)


_PKT = ZoneInfo("Asia/Karachi")  # the day, for counting, as Shalamar and its families have it


class Waiting(NamedTuple):
    """A reply that is kept (store/replies.py) and not sent yet: its place there, the chatbot it is
    from ("" for the platform's own), its items, the state on their buttons, how many have gone and the case
    it is about."""

    kept: int
    bot: str
    items: list
    token: str = ""
    sent: int = 0
    case: str | None = None


class Router:
    def __init__(
        self,
        store: Any,
        plugged: Sequence[tuple[Description, Bot]] = (),
        *,
        left_out: Sequence[LeftOut] = (),
        channel: str,
        send: Callable[[str, dict], object],
        upload: Callable[[Path], str | None],
        require_enrolment: bool = True,
        lock: Callable[[str], AbstractContextManager] = lambda _number: nullcontext(),
        template: Callable[[str, str], None] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`plugged`: the chatbots on the number, in their menu order, each with its description
        (plug.load); `left_out`: those that could not be loaded, of which staff are told. `send` sends
        one WhatsApp message body (False if it did not go); `upload` gives Meta's id for a file.
        `require_enrolment` off only for testing: every number may use every chatbot. `lock` is a
        number's own lock (its messages are taken one at a time) and `template` sends WhatsApp's
        approved template, for a chatbot's scheduled round (`Outbox`)."""
        self.store, self.channel = store, channel
        self._lock, self._template = lock, template
        self.stopping = threading.Event()  # set to end the scheduled rounds (run_rounds)
        self._send, self._upload, self._now = send, upload, now
        self.require_enrolment = require_enrolment
        self.described: dict[str, Description] = {}
        self.bots: dict[str, Bot] = {}
        for d, bot in plugged:
            self.described[d.programme] = d
            self.bots[d.programme] = bot
        self._threads = {
            name: ThreadPoolExecutor(max_workers=THREADS, thread_name_prefix=f"bot-{name}") for name in self.bots
        }
        self._own = ThreadPoolExecutor(max_workers=OWN_THREADS, thread_name_prefix="platform")
        self.states = BotStates(left_out)  # which chatbots are working, for System status
        for gone in left_out:
            self._left_out(gone)
        self._calls = Calls([Loaded(d.programme, d, bot) for d, bot in plugged])  # what a reminder asks of them
        self.signup = SignUp(
            self.store, self.described, self._hooks, not_available=self._shut, require_enrolment=require_enrolment
        )
        self._heard_day = ""
        self._heard_today: set[str] = set()  # unknown numbers sent a voice note today (hashed)
        # The chatbot each number's message is being handed to, for the staff alert if it fails
        # (whatsapp._could_not_answer); set as a message is routed.
        self.answering: dict[str, str] = {}
        self._message_id: dict[str, str] = {}  # the message of each number's being answered now
        # A choice sent as numbered text, per number: what each number answers (items.Sent).
        self.numbered: dict[str, dict[str, dict]] = {}
        self.untagged: set[str] = set()  # chatbots whose messages do not say their language

    def _hooks(self, programme: str) -> Any:
        """What answers a chatbot's sign-up hooks (src/shalamar/signup.py)."""
        return self.bots.get(programme)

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

    def working_on(self, sender: str) -> str | None:
        """The chatbot this number's latest message was handed to, or None if it had not got that
        far (the menu, or before routing)."""
        return self.answering.get(sender)

    # ------------------------------------------------------------------
    def handle(self, message: dict, text: str | None) -> None:
        sender = message.get("from", "")
        self.answering.pop(sender, None)
        self._message_id[sender] = message.get("id", "")
        if not self.bots:
            # Every chatbot listed failed to load (staff were alerted for each, _left_out): the
            # family gets the platform's "not available" line, with what to do in an emergency,
            # rather than an empty menu.
            self._tell(sender, NOT_AVAILABLE, None, _came(text, message))
            return
        message, text = self._numbered_answer(sender, message, text)
        if self._emergency(sender, _came(text, message)):
            return
        if signing := self._sign_up(
            sender, lambda: self.signup.gate(self.channel, sender, text, chatlog.unread(message))
        ):
            self._deliver(sender, signing)
            self._after_sign_up(sender)
            return
        asking = self.store.signup_asking(sender) or ""
        if asking.startswith((CONSENT, VOICE)) and (waiting := asking.split(":", 1)[1]) in self.described:
            # The answer about the voice notes, or to a chatbot's consent: on to that chatbot, which asks for it.
            self._to_bot(sender, waiting, message, text)
            return
        if self._reminder_answered(sender, text) or self._voice_switched(sender, text):
            return
        if len(loaded := self._available()) == 1:
            # One chatbot: no menu, everything goes to it.
            (only,) = loaded
            self._to_bot(sender, only, message, text)
            return
        talking_to = (self.store.route(sender) or {}).get("bot")
        if (
            talking_to in self.bots
            and not self._to_another(sender, talking_to, text)
            and self._staff_have_it(sender, talking_to, message, text)
        ):
            return
        # Only this family's chatbots are asked: one that hangs holds up no other chatbot's families.
        theirs = self._programmes(sender)
        if waiting := next((p for p in self.bots if p in theirs and self._asks(p, "awaits_reply", sender)), None):
            self.answering[sender] = waiting
            self._answer_message(sender, waiting, message, text)
            return
        said = _tidy(text)
        came = _came(text, message)
        if said in MENU_WORDS:
            self._menu(sender, came)
            return
        route = self.store.route(sender)
        if route and route["menu_open"]:
            pick = next((bot for bot, words in self._picks().items() if said in words), None)
            if pick is None:
                self._reminded_or_menu(sender, message, text)
            else:
                self._pick(sender, pick, came)
            return
        if route is None:
            self._reminded_or_menu(sender, message, text)
            return
        bot = route["bot"] if route["bot"] in self._available() else None
        recent = self._now() - datetime.fromisoformat(route["last_at"]) < QUIET
        if (bot and recent and not route["finished"]) or (
            bot and recent and self._asks(bot, "follows_outcome", sender, text or "")
        ):
            self._to_bot(sender, bot, message, text)
        else:
            self._reminded_or_menu(sender, message, text)

    def _to_another(self, sender: str, bot: str, text: str | None) -> bool:
        """Whether a family whose chatbot (`bot`) is stopped or paused asks for another that is not:
        "menu", or a choice from the menu they have open."""
        if not self._off(sender, bot) or self.store.doctor_active(self.channel, sender):
            return False
        said, route = _tidy(text), self.store.route(sender) or {}
        picks = {w for words in self._picks().values() for w in words} if route.get("menu_open") else set()
        if said not in MENU_WORDS and said not in picks:
            return False
        return any(p != bot and not self._off(sender, p) for p in self._available() if p in self._programmes(sender))

    def _reminded_or_menu(self, sender: str, message: dict, text: str | None) -> None:
        """A message that is part of no check: to the chatbot whose medicine reminder this number was
        sent and has not answered, for it may be about that ("she has a rash"); else the menu."""
        reminded = medicine.waiting(self.store, self.channel, sender, self._now())
        if bot := next((p for p in reminded if p in self.bots and self._open_to(sender, p)), None):
            self._to_bot(sender, bot, message, text)
        else:
            self._menu(sender, _came(text, message))

    def _reminder_answered(self, sender: str, text: str | None) -> bool:
        """An answer to a medicine reminder (src/shalamar/medicine.py), whatever the family is in the
        middle of: recorded and answered here, and True. Only for a programme open to this number and
        agreed to. While the chatbot is stopped or paused, only a tap that reports a reaction is taken,
        since that is an emergency; and words typed while a doctor is talking with them are the doctor's,
        though a tap on a reminder is still its answer."""
        typed = not (text or "").startswith(medicine.TAP)
        doctor_has_it = typed and self.store.doctor_active(self.channel, sender) is not None
        words = {p: d.reminders for p, d in self.described.items() if d.reminders and self._open_to(sender, p)}

        def yes_or_no(programme: str, said: str) -> bool | None:
            if not self._calls.has(programme, "yes_or_no"):
                return None
            try:
                return self._calls(programme, "yes_or_no", said)
            except Calls.Failed:  # logged: its words are then an ordinary message
                return None

        def work() -> Waiting | None:
            got = medicine.answer(self.store, words, self.channel, sender, text, calls=self._calls, yes_or_no=yes_or_no,
                                  held=lambda p: self._held(sender, p) or doctor_has_it, now=self._now())  # fmt: skip
            if got is None:
                return None
            course, replies = got
            self.answering[sender] = course["programme"]
            self._keep_reminder(course, text, replies)
            return self._to_send(sender, course["programme"], to_items(replies), case=course["case_ref"])

        reply = self._saved(None, work)
        if reply is None:
            return False
        self._deliver(sender, reply)
        return True

    def _keep_reminder(self, course: dict, said: str | None, replies: list[Reply]) -> None:
        chatlog.keep(self.store, self.channel, course["sender_id"], medicine.exchange(course, said, replies),
                     programme=course["programme"], require_enrolment=self.require_enrolment)  # fmt: skip

    def _open_to(self, sender: str, programme: str) -> bool:
        """A code of this programme's accepted on the number, and its consent agreed."""
        unlocked = not self.require_enrolment or self.store.programme_unlocked(sender, programme)
        return unlocked and self.signup.signed_up(sender, programme)

    def _held(self, sender: str, programme: str) -> bool:
        """No reminder goes to this number now: this programme's chatbot is stopped for the family or
        paused for every one. A dose is not missed because a doctor is talking with them."""
        return self._off(sender, programme)

    def run_reminders(self, bot: str, now: datetime | None = None) -> list[str]:
        """This chatbot's medicine reminders that have fallen due, if it has any. None while it is
        paused for every family."""
        words = self.described[bot].reminders
        if words is None or self.store.paused(bot):
            return []

        def deliver(course: dict, replies: list[Reply]) -> bool:
            went = self._items(course["sender_id"], bot, to_items(replies), about=course["message_id"],
                               case=course["case_ref"])  # fmt: skip
            if went:
                self._keep_reminder(course, None, replies)
            return went

        return medicine.run_due(self.store, bot, words, self.channel, deliver, calls=self._calls,
                                held=lambda number: self._held(number, bot), lock=self._lock,
                                now=now or self._now())  # fmt: skip

    def _numbered_answer(self, sender: str, message: dict, text: str | None) -> tuple[dict, str | None]:
        """A number typed after a choice that went as numbered text, as a tap on that option. Only
        the message straight after it: a later "2" is an answer to something else."""
        waiting = self.numbered.pop(sender, None)
        said = (text or "").strip().translate(_URDU_DIGITS)
        if not waiting or message.get("type") != "text" or said not in waiting:
            return message, text
        option = waiting[said]
        tapped = {"type": "button_reply", "button_reply": {"id": option["id"], "title": option["title"]}}
        token, answer = split_tap(option["id"])
        return {**message, "type": "interactive", "interactive": tapped}, (
            answer if token else answer or option["title"]
        )

    def _sign_up(self, sender: str, answer: Callable[[], Said | None]) -> Waiting | None:
        """Sign-up's answer, saved with what it changes and ready to send; None when the message is not
        sign-up's."""

        def work() -> Waiting | None:
            said = answer()
            return None if said is None else self._laid_out(sender, said)

        return self._saved(None, work)

    def _laid_out(self, sender: str, said: Said) -> Waiting:
        """Sign-up's answer made into items in the layout of the chatbot it is about, with that chatbot's
        state on its buttons."""
        bot = self.bots.get(said.programme or "")
        layout = getattr(bot, "reply_items", None)
        made = layout(said.replies) if callable(layout) else to_items(said.replies)
        token = ""
        if callable(state := getattr(bot, "tap_state", None)):
            try:
                token = str(state(sender) or "")
            except Exception:  # the buttons go untagged, the words still go
                log.exception("a chatbot's state could not be read", extra={"bot": said.programme})
        return self._to_send(sender, said.programme or "", made, token)

    # ---- replies: kept with the answer, then sent ----------------------------------------------
    def _to_send(self, sender: str, bot: str, items: list, token: str = "", case: str | None = None) -> Waiting:
        """These items written down, in the save under way, until they have gone (`_deliver`)."""
        kept = self.store.keep_reply(self.channel, sender, bot, to_json(items), token=token,
                                     message_id=self._message_id.get(sender, ""), case_ref=case)  # fmt: skip
        return Waiting(kept, bot, items, token, case=case)

    def _deliver(self, sender: str, reply: Waiting, sent: list[int] | None = None) -> bool:
        """A kept reply sent, from where it had got to, and crossed off. False if any did not go. Stopped
        part-way, it stays, for `send_waiting`: at worst one message goes twice, never none."""
        try:
            went = self._items(sender, reply.bot, reply.items, reply.token, sent, reply=reply)
        except Exception:  # the family is told, and staff alerted, by whoever asked
            self.store.reply_done(reply.kept)
            raise
        self.store.reply_done(reply.kept)
        return went

    def send_waiting(self, sender: str) -> None:
        """This number's replies that the service was stopped before sending: sent now, in order, and
        their staff told. Not to a family whose chatbot has since been stopped, paused or withdrawn
        from, nor after a day, when WhatsApp no longer takes them: staff are asked to phone."""
        for row in self.store.replies_waiting(self.channel, sender):
            bot, case = row["programme"], row["case_ref"]
            reply = Waiting(row["id"], bot, from_json(row["items"]), row["token"], row["sent"], case)
            old = self._now() - datetime.fromisoformat(row["at"]) >= QUIET
            gone = bool(bot) and (
                bot not in self.bots or self._off(sender, bot) or self.store.consent(sender, bot) == "withdrawn"
            )
            went = False
            if old or gone:
                for item in reply.items[reply.sent :]:
                    self._not_sent(sender, bot, item, "the service stopped before it was sent", case)
                self.store.reply_done(reply.kept)
            else:
                log.warning("a reply kept from before a stop is sent now", extra={"family": masked(sender), "bot": bot})
                try:
                    went = self._deliver(sender, reply)
                except Exception:  # the family's new message is still answered
                    log.exception("a kept reply could not be sent", extra={"family": masked(sender), "bot": bot})
            alert_programmes(
                self.store,
                [bot] if bot else sorted(self._programmes(sender)),
                "reply_late",
                SENT_LATE if went else NEVER_SENT,
                level="warn" if went else "bad",
                sender_id=sender,
                key=f"reply_late:{reply.kept}",
                **(case_fields(self.store, bot, case) if bot in self.bots else {}),
            )

    def _run(self, bot: str, call: Callable[..., Any], *args: Any, within: float | None = None) -> Any:
        """One call to a chatbot, on its own threads within its time limit (or `within`, if sooner)."""
        waiting = self._threads[bot].submit(call, *args)
        limit = self.described[bot].time_limit
        try:
            return waiting.result(timeout=min(limit, within) if within else limit)
        except TookTooLong:
            waiting.cancel()
            raise

    def _saved(self, bot: str | None, call: Callable[..., Any], *args: Any, within: float | None = None) -> Any:
        """One call to a chatbot that may change something, on its own threads within its time limit (None:
        the platform's own work, on threads kept for it): everything it changes is saved together when it ends (store/one_save.py). If it fails, or
        takes too long, nothing of it is kept but its urgent alerts, and the error is raised: the
        family is where it was before the message."""
        save = Save()

        def work() -> Any:
            with self.store.saving(save):
                return call(*args)

        waiting = (self._threads[bot] if bot else self._own).submit(work)
        limit = self.described[bot].time_limit if bot else OWN_LIMIT
        try:
            return waiting.result(timeout=min(limit, within) if within else limit)
        except BaseException as failed:
            if isinstance(failed, TookTooLong):
                waiting.cancel()
                if not save.drop():
                    return waiting.result()  # it was saved just as the time ran out
            self._keep_urgent(bot, save)
            raise

    def _keep_urgent(self, bot: str | None, save: Save) -> None:
        """The urgent alerts of an answer that was not kept, without the case if that went with it."""
        known = getattr(self.bots[bot], "has_case", None) if bot else None
        for alert in urgent(save.alerts):
            ref = alert["case_ref"]
            try:
                if bot and ref and callable(known) and not self._run(bot, known, ref):
                    alert = {**alert, "case_ref": None}
                self.store.add_alert(alert.pop("kind"), alert.pop("title"), **alert)
            except Exception:
                log.exception("an urgent alert could not be kept", extra={"bot": bot})

    def _asks(self, bot: str, hook: str, *args: Any) -> bool:
        """A chatbot's optional yes-or-no hook (awaits_reply, follows_outcome): no if it has none,
        or it is slow or fails (logged)."""
        call = getattr(self.bots.get(bot), hook, None)
        if not callable(call):
            return False
        try:
            return bool(self._run(bot, call, *args))
        except Exception:
            log.exception("a chatbot hook failed", extra={"bot": bot, "hook": hook})
            return False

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
        said = self._sign_up(sender, lambda: self.signup.pending(self.channel, sender, text, bot, what))
        if said is None:
            return False
        self._deliver(sender, said)
        if self.signup.signed_up(sender, bot) and not self._opened_at_consent(bot):
            self._plugged(sender, bot, _opening, self.bots[bot], sender, None)
        else:
            self._save(sender, bot, menu=False, finished=False)
        return True

    def _opened_at_consent(self, bot: str) -> bool:
        """A chatbot whose sign-up `begin` hook starts it as the consent is agreed (its first
        question goes with the thanks), so it is not opened again."""
        return callable(getattr(self.bots.get(bot), "begin", None))

    def _available(self) -> list[str]:
        """The chatbots on the number, in their order."""
        return list(self.described)

    def _picks(self) -> dict[str, set[str]]:
        """What picks each chatbot while the menu waits: its number (in any language's digits), its
        button and its own pick words."""
        numbers = {i: {_number(i, code) for code in languages.codes()} for i in range(1, len(self.described) + 1)}
        return {
            p: {*numbers[i], f"menu:{p}", _tidy(d.button), *(_tidy(w) for w in d.pick_words)}
            for i, (p, d) in enumerate(self.described.items(), 1)
        }

    def _programmes(self, sender: str) -> set[str]:
        return set(self._available()) if not self.require_enrolment else self.store.programmes(sender)

    def _save(self, sender: str, bot: str | None, *, menu: bool, finished: bool) -> None:
        self.store.save_route(sender, bot=bot, menu_open=menu, finished=finished, at=self._now().isoformat())

    def _menu(self, sender: str, came: tuple[str | None, bool] = (None, False)) -> None:
        route = self.store.route(sender)
        self._save(sender, route["bot"] if route else None, menu=True, finished=bool(route and route["finished"]))
        language = self.store.family_language(sender)
        # Read aloud for a family that has the voice notes on, before the words (as the questions
        # are): its own recording in a language other than English (voice.menu), else line by line.
        note = voice.recording("voice.menu", language) if language and language != languages.BASE else None
        if note and voice.reads_aloud(self.store, sender) and (media := self._upload(find_media(note))):
            self._send(sender, {"type": "audio", "audio": {"id": media}})
        shown = list(self.described.values())
        lines = [_say(MENU, language), *(f"{i}. {_say(d.menu_line, language)}" for i, d in enumerate(shown, 1))]
        body = "\n".join([*lines, "", _say(BACK, language)])
        if not any(voice.recording("voice.menu", code) for code in languages.others()):
            english = "\n".join([MENU, *(d.menu_line for d in shown), "", BACK])
            for spoken in self._aloud(sender, english):
                self._send(sender, spoken)
        self._send(sender, {"type": "interactive", "interactive": self._choices(shown, body, language)})
        self._keep(sender, None, came, [Reply("menu", body)])
        self.store.audit("menu_shown", channel=self.channel, sender_id=sender)

    @staticmethod
    def _choices(shown: list[Description], body: str, language: str | None) -> dict:
        """The menu's taps: a button each for up to 3 chatbots, else a list of up to 10. Nothing is
        cut: each chatbot's button and menu line were checked against WhatsApp's limits when it
        was loaded (plug.description_problem)."""
        said = language or "en"
        if len(shown) <= BUTTONS_MAX:
            buttons = [
                {"type": "reply", "reply": {"id": f"menu:{d.programme}", "title": translation.say(d.button, said)}}
                for d in shown
            ]
            return {"type": "button", "body": {"text": body}, "action": {"buttons": buttons}}
        rows = [
            {
                "id": f"menu:{d.programme}",
                "title": translation.say(d.button, said),
                "description": translation.say(d.menu_line, said),
            }
            for d in shown[:ROWS_MAX]
        ]
        return {
            "type": "list",
            "body": {"text": body},
            "action": {"button": translation.say(LIST_BUTTON, said), "sections": [{"rows": rows}]},
        }

    def _pick(self, sender: str, bot: str, came: tuple[str | None, bool] = (None, False)) -> None:
        if bot not in self._available() or bot not in self._programmes(sender):
            self._tell(sender, self.described[bot].register_line, None, came)
            self.store.audit("programme_not_registered", channel=self.channel, sender_id=sender, detail=bot)
            return
        if self._needs_code(sender, bot, came):
            return
        self.store.audit("menu_choice", channel=self.channel, sender_id=sender, detail=bot)
        self.answering[sender] = bot
        if self._off(sender, bot):  # not opened while paused, or stopped for them
            self._not_available(sender, bot, (None, False))
            return
        if self._signing(sender, bot, None):
            return
        self._plugged(sender, bot, _opening, self.bots[bot], sender, self.described[bot].name)

    def _to_bot(self, sender: str, bot: str, message: dict, text: str | None) -> None:
        if self._needs_code(sender, bot, _came(text, message)):
            return
        self.answering[sender] = bot
        if self._off(sender, bot, text) and self._staff_have_it(sender, bot, message, text):
            return
        if self._signing(sender, bot, text, chatlog.unread(message)):
            return
        if not self._staff_have_it(sender, bot, message, text):
            self._answer_message(sender, bot, message, text)

    def _answer_message(self, sender: str, bot: str, message: dict, text: str | None) -> None:
        """One message for this chatbot, answered (on its own threads) and sent."""
        self._plugged(
            sender,
            bot,
            _answer,
            self.bots[bot],
            sender,
            tap_of(message),
            text,
            chatlog.unread(message),
            message.get("id"),
            came=_came(text, message),
        )

    def _staff_have_it(self, sender: str, bot: str, message: dict, text: str | None) -> bool:
        """Whether staff have the family (src/shalamar/staff_actions.py), so that the chatbot is not given
        their message: it is stopped for them or paused for everyone (`_not_available`), or a doctor is
        talking with them (`_to_doctor`). Kept for staff to see either way.

        During a doctor's chat an emergency in the chatbot's own words is still answered, and a voice
        note or photo, which staff cannot open either, still goes to the chatbot, which asks the family
        to type."""
        if self._off(sender, bot, text):
            self._not_available(sender, bot, _came(text, message))
        elif text is not None and (doctor := self.store.doctor_active(self.channel, sender)):
            self.answering[sender] = bot
            if not (reply := self._own_emergency(sender, bot, text, ends=True)):
                reply = self._to_doctor(sender, bot, doctor, text)
            if reply:
                self._deliver(sender, reply)
        else:
            return False
        log.info("a message kept for staff", extra={"family": masked(sender), "bot": bot})
        return True

    def _not_available(self, sender: str, bot: str, came: tuple[str | None, bool]) -> None:
        """A family writing to a chatbot that is stopped for them or paused for everyone: told so, every
        time (silence looks like a broken chatbot), and what they wrote kept."""
        self.answering[sender] = bot
        case, about = self._case_of(bot, sender), self._about(sender, bot)

        def work() -> Waiting | None:
            line = self._shut(sender, bot, came[0], case=case, about=about)
            told = (Reply("note", line),) if line else ()
            exchange = Exchange(came[0], told, case=case, typed=came[1])
            chatlog.keep(self.store, self.channel, sender, exchange, programme=bot,
                         require_enrolment=self.require_enrolment)  # fmt: skip
            return self._to_send(sender, bot, to_items(list(told)), case=case) if told else None

        if reply := self._saved(None, work):
            self._deliver(sender, reply)

    def _shut(
        self, sender: str, bot: str, text: str | None, *, case: str | None = None, about: dict | None = None
    ) -> str:
        """What a family is told by a chatbot that is stopped for them or paused for everyone, in its
        words; "" when it is neither. Noted, so that they are told when it is back on, and its staff
        alerted once for each stop or pause."""
        d = self.described[bot]
        if pause := self._paused_for(sender, bot, text):
            scope, since, kind, title = "all", pause["at"], "paused_writing", PAUSED_WRITING
            line = d.paused_line or NOT_AVAILABLE
        elif stop := self._stopped(sender, bot):
            scope, since, kind, title = "family", stop["at"], "stopped_writing", STOPPED_WRITING
            line = d.stopped_line or NOT_AVAILABLE
        else:
            return ""
        self.store.record_notice(scope, since, self.channel, sender, bot)
        self.store.add_alert(
            kind,
            title,
            level="warn",
            sender_id=sender,
            programme=bot,
            key=f"{kind}:{bot}:{sender}:{since}",
            **(self._about(sender, bot) if about is None else about),
        )
        return line

    def _to_doctor(self, sender: str, bot: str, doctor: dict, text: str) -> Waiting | None:
        """A message for the doctor who is talking with this family: even a "yes", which would otherwise
        answer the chatbot's waiting question. The doctor is alerted once a chat. The first message
        after each of the doctor's is confirmed; the rest of a back-and-forth is not, as in any chat
        with a person."""
        case, about = self._case_of(bot, sender), self._about(sender, bot)

        def work() -> Waiting | None:
            answers = self.store.last_out_kind(self.channel, sender) == "doctor"
            told = [Reply("note", SENT_TO_STAFF)] if answers else []
            exchange = Exchange(text, (*told, Reply("to_doctor", data={"by": doctor["by"]})), case=case, typed=True)
            chatlog.keep(self.store, self.channel, sender, exchange, programme=bot,
                         require_enrolment=self.require_enrolment)  # fmt: skip
            self.store.add_alert(
                "doctor_reply",
                DOCTOR_REPLY.format(by=doctor["by"]),
                level="info",
                sender_id=sender,
                programme=bot,
                key=f"doctor_reply:{sender}:{doctor['until']}",
                **about,
            )
            return self._to_send(sender, bot, to_items(told), case=case) if told else None

        return self._saved(None, work)

    def _about(self, sender: str, bot: str) -> dict:
        """What an alert about this family links to and says: its case, and who it is about where the
        chatbot says ("Sana (Mother, •••4567)")."""
        fields = case_fields(self.store, bot, case := self._case_of(bot, sender))
        subject = name = ""
        try:
            if case and self._calls.has(bot, "case_subject"):
                subject = str(self._calls(bot, "case_subject", case) or "")
            if subject and self._calls.has(bot, "subject_label"):
                name = str(self._calls(bot, "subject_label", subject) or "")
        except Calls.Failed:  # logged: the alert goes without the name
            pass
        number = ", ".join(x for x in (self.store.relation_of(sender), staff_actions.who("phone", sender)) if x)
        return {
            **fields,
            "subject": subject or None,
            "detail": f"{name or 'A family'} ({number})" if number else name or "A family",
        }

    def _voice_switched(self, sender: str, text: str | None) -> bool:
        """ "voice off" or "voice on" from a family signed up to a chatbot that is on for them: the voice
        notes stop or start, for every chatbot, and True. The words are the only switch on WhatsApp, so
        the reply names the other one."""
        if text is None or (wanted := wants_voice(text)) is None:
            return False
        on = [p for p in self.bots if p in self._programmes(sender) and self._open_to(sender, p)]
        on = [p for p in on if not self.staff_have(sender, p)]
        if not on:
            return False
        talking_to = (self.store.route(sender) or {}).get("bot")
        bot = talking_to if talking_to in on else on[0]
        case = self._case_of(bot, sender)

        def work() -> Waiting:
            self.store.set_family_read_aloud(sender, wanted)
            self.store.audit("read_aloud_switched", channel=self.channel, sender_id=sender,
                             detail="on" if wanted else "off")  # fmt: skip
            told = Reply("note", WORDS["read_aloud"]["turned_on" if wanted else "turned_off"])
            chatlog.keep(self.store, self.channel, sender, Exchange(text, (told,), case=case), programme=bot,
                         require_enrolment=self.require_enrolment)  # fmt: skip
            return self._to_send(sender, bot, to_items([told]), case=case)

        self._deliver(sender, self._saved(None, work))
        return True

    def staff_have(self, sender: str, bot: str) -> bool:
        """This chatbot is stopped for this number's family or paused for every family, or a doctor
        is talking with them."""
        return bool(self._off(sender, bot) or self.store.doctor_active(self.channel, sender))

    def _off(self, sender: str, bot: str, text: str | None = None) -> bool:
        """This chatbot is stopped for this number's family, or paused for every family."""
        return bool(self._stopped(sender, bot) or self._paused_for(sender, bot, text))

    def _paused_for(self, sender: str, bot: str, text: str | None = None) -> dict | None:
        """The pause of this chatbot that holds this number, writing `text`. Before an update it lets
        families finish: not one in the middle of a check, unless what they write would start it again
        (the chatbot's optional `starts_again`), nor one answering what the chatbot asked them (a
        check-in) or still speaking of their result ("I can't get there")."""
        pause = self.store.paused(bot)
        if not pause or not pause["finishing"]:
            return pause
        said = text or ""
        if self.store.paused_for(bot, sender) is None and not self._asks(bot, "starts_again", sender, said):
            return None
        if self._asks(bot, "awaits_reply", sender) or self._asks(bot, "follows_outcome", sender, said):
            return None
        return pause

    def _stopped(self, sender: str, bot: str) -> dict | None:
        """Staff's stop of this chatbot for this number's family, if they have stopped it."""
        household = self.store.family_of(self.channel, sender)
        return self.store.held(household, bot) if household else None

    def _plugged(
        self,
        sender: str,
        bot: str,
        call: Callable[..., tuple],
        *args,
        came: tuple[str | None, bool] = (None, False),
        **kwargs,
    ) -> None:
        """A chatbot's answer, on its own threads and within its time limit: what it changes, its
        entry in the conversation log and where the number stands are saved together (`_saved`), then
        it is sent. Slow or failing: nothing is kept but an urgent alert, the family gets the
        platform's "not available" line and staff are alerted; a late answer is never sent.
        `call` gives the chatbot's answer and what came in, to keep (`came`, until it answers)."""
        d = self.described[bot]

        def work() -> Waiting:
            """Its answer, and all there is to keep of it, on its own thread in one save."""
            answer, told = call(*args)
            finished = bool(self.bots[bot].finished(sender))
            state = getattr(self.bots[bot], "tap_state", None)
            token = str(state(sender) or "") if callable(state) else ""
            items, kept = unpack(self.bots[bot], answer)
            case_of = getattr(self.bots[bot], "case_of", None)
            case = case_of(sender) if callable(case_of) else None
            if kept is None:  # it keeps nothing itself: what came in and its answer, under its case
                kept = (Exchange(told[0], tuple(items), case=case, typed=told[1]),)
            for exchange in kept:
                chatlog.keep(self.store, self.channel, sender, exchange, programme=bot,
                             require_enrolment=self.require_enrolment)  # fmt: skip
            self._save(sender, bot, menu=False, finished=finished)
            return self._to_send(sender, bot, items, token, case)

        try:
            reply = self._saved(bot, work)
        except TookTooLong:
            log.error("a chatbot took too long", extra={"family": masked(sender), "bot": bot, "seconds": d.time_limit})
            self._failed(sender, bot, "bot_slow", TOO_SLOW.format(name=d.name), came)
            return
        except KeyboardInterrupt:
            raise
        except BaseException:  # whatever the chatbot raises or answers, sys.exit included: the family
            # is answered, the others carry on (review H5)
            log.exception("a chatbot could not answer", extra={"family": masked(sender), "bot": bot})
            self._failed(sender, bot, "error", COULD_NOT_ANSWER, came)
            return
        if bot not in self.untagged and any(not getattr(item, "lang", "") for item in reply.items):
            self.untagged.add(bot)  # said once for each chatbot, not for every message
            log.info("a chatbot's messages do not say their language", extra={"bot": bot})
        sent: list[int] = []
        self._deliver(sender, reply, sent)
        if not sum(sent):
            # Nothing of its answer could go (none, too long, unreadable): the family is told it is
            # not available and its staff are alerted, never silence.
            log.error("a chatbot answer could not be sent", extra={"family": masked(sender), "bot": bot})
            self._failed(sender, bot, "error", COULD_NOT_ANSWER)
        else:
            self.states.worked(bot, ANSWER)
        self._bot_alerts(sender, bot)

    def _needs_code(self, sender: str, bot: str, came: tuple[str | None, bool]) -> bool:
        """A programme opens for a number only once one of its own codes has been accepted on it
        (src/shalamar/codes.py): any code lets the number in, but each programme needs its own.
        Until then the number is asked for its code, in the agreed words, and True."""
        if not self.require_enrolment or self.store.programme_unlocked(sender, bot):
            return False
        self._tell(sender, acc.SEND_CODE, bot, came)
        self.store.audit("programme_code_needed", channel=self.channel, sender_id=sender, detail=bot)
        return True

    def _emergency(self, sender: str, came: tuple[str | None, bool]) -> bool:
        """Typed words with a shared emergency in them (src/shalamar/emergencies.py): answered at once,
        whatever is open, and True. Only for the programmes that are on for this number (`_is_on`);
        staff of each are alerted, about their own programme alone.

        The family gets the reply of the chatbot it is part-way through a check with, or of the only
        one it has (its `emergency` hook, which alerts its own staff); with several and no check under
        way, or a chatbot with no reply within EMERGENCY_WAIT, the platform's own. Nothing else
        changes: the menu and any other chatbot stay as they were."""
        text, typed = came
        if not typed or not emergencies.found(text):
            return False
        open_to = [p for p in self.bots if self._is_on(sender, p)]
        if not open_to:
            return False
        route = self.store.route(sender) or {}
        under_way = route.get("bot") if not route.get("finished") and not route.get("menu_open") else None
        asked = under_way if under_way in open_to else open_to[0] if len(open_to) == 1 else None
        for programme in open_to:
            if programme != asked:
                self._emergency_alert(sender, programme, text or "", None)
        self.store.audit("emergency_typed", channel=self.channel, sender_id=sender, detail=",".join(open_to))
        if asked:
            if (reply := self._own_emergency(sender, asked, text, ends=bool(under_way))) and self._deliver(
                sender, reply
            ):
                return True
            self._emergency_alert(sender, asked, text or "", self._case_of(asked, sender) if under_way else None)
        self._tell(sender, EMERGENCY["reply"], asked, came)
        self._send(sender, {"type": "location", "location": EMERGENCY["place"]})
        return True

    def _own_emergency(self, sender: str, bot: str, text: str | None, *, ends: bool = False) -> Waiting | None:
        """This chatbot's reply to an emergency in these words, its staff alerted (its optional `emergency`
        hook), kept in the conversation with the words; None if it has none, finds none, or is slow or
        fails. `ends`: where the number then stands is saved with it, as after any answer of the chatbot's."""
        call = getattr(self.bots[bot], "emergency", None)
        if not callable(call):
            return None
        case = self._case_of(bot, sender)

        def work() -> Waiting | None:
            replies = call(self.channel, sender, text)
            if not replies:
                return None
            exchange = Exchange(text, tuple(replies), case=case, typed=True)
            chatlog.keep(self.store, self.channel, sender, exchange, programme=bot,
                         require_enrolment=self.require_enrolment)  # fmt: skip
            if ends:
                self._save(sender, bot, menu=False, finished=bool(self.bots[bot].finished(sender)))
            return self._laid_out(sender, Said(list(replies), bot))

        try:
            return self._saved(bot, work, within=EMERGENCY_WAIT)
        except Exception:
            log.exception("a chatbot's emergency reply failed", extra={"family": masked(sender), "bot": bot})
            return None

    def _is_on(self, sender: str, programme: str) -> bool:
        """Whether this programme answers this number: registered for it, a code of it accepted, and
        neither the number nor the chatbot switched off, stopped or paused."""
        if self._off(sender, programme):
            return False
        if not self.require_enrolment:
            return True
        if programme not in self.store.programmes(sender):
            return False
        if acc.state_of(self.store.enrolment(sender)) in (acc.UNKNOWN, acc.DISABLED):
            return False
        return self.store.programme_unlocked(sender, programme)

    def _emergency_alert(self, sender: str, programme: str, text: str, case: str | None) -> None:
        """Staff of this programme told to phone, once a check (once an hour outside one). The words
        only where the family has agreed to its consent."""
        about = case or f"{self._now():%Y-%m-%dT%H}"
        self.store.add_alert(
            "emergency_typed",
            EMERGENCY_ALERT,
            level="bad",
            detail=text[:200] if self.store.consent(sender, programme) == "agreed" else "",
            sender_id=sender,
            programme=programme,
            key=f"emergency_typed:{programme}:{sender}:{about}",
            **case_fields(self.store, programme, case),
        )

    def _aloud(self, sender: str, words: str) -> list[dict]:
        """The voice note that reads these words aloud, for a family who has them on (voice off
        stops them), from the recordings any chatbot or the platform has (voice.for_text): one
        recording, or several joined into one note (oggjoin); with VOICE_JOIN off, or if joining
        fails, only the first (a result's headline). Always one note per message, and never at the
        cost of the words: empty when nothing is recorded or the note cannot be made. A number
        nobody registered gets at most one a day (_unknown_heard)."""
        language = self.store.family_language(sender)
        if not words:
            return []
        if language is None:
            # No language chosen yet: each language's recording, in their order, in one note.
            if self.store.family_read_aloud(sender) is False:
                return []
            parts = [part for code in languages.codes() for part in voice.for_text(words, code)]
        elif not voice.reads_aloud(self.store, sender):
            return []
        else:
            parts = voice.for_text(words, language)
        if not parts or not self._unknown_heard(sender):
            return []
        note = parts[0]
        if len(parts) > 1 and settings.get().voice_join:
            try:
                note = self._joined(parts)
            except Exception:  # a full disk, a damaged recording: the first line alone, the words still go
                log.exception("a voice note could not be joined", extra={"family": masked(sender)})
                note = parts[0]
        out = render(Item("voice", file=note), "", self._upload, lambda w: w)
        return [] if isinstance(out, str) else out.bodies

    def _joined(self, parts: list[Path]) -> Path:
        """One note of these recordings, made once and kept beside the database. Named from what
        the recordings hold, so a line recorded again makes a new note (never the old words); written
        under a name of its own, then renamed, so a half-written note is never kept or sent."""
        digest = hashlib.sha256()
        for part in parts:
            digest.update(hashlib.sha256(part.read_bytes()).digest())
        note = self._voice_dir / f"{digest.hexdigest()[:32]}.ogg"
        if not note.is_file():
            partial = note.with_name(f".{note.stem}.{threading.get_ident()}.part")
            try:
                oggjoin.join(parts, partial)
                partial.replace(note)
            finally:
                partial.unlink(missing_ok=True)
        return note

    def _unknown_heard(self, sender: str) -> bool:
        """A number nobody registered: one voice note a day at most, so it cannot
        be made to fetch audio without end; the words always go. Counted in memory only, by a hash of
        the number, for the day in Pakistan time; nothing about the number is stored."""
        if self.store.enrolment(sender) is not None:
            return True
        today = datetime.now(_PKT).date().isoformat()
        if self._heard_day != today:
            self._heard_day, self._heard_today = today, set()
        key = hashlib.sha256(sender.encode()).hexdigest()
        if key in self._heard_today:
            return False
        self._heard_today.add(key)
        return True

    @property
    def _voice_dir(self) -> Path:
        """Where joined voice notes are kept, beside the database (made once per set of parts)."""
        return voice.notes_dir(getattr(self.store, "path", None) or settings.get().triage_db)

    def _tell(
        self, sender: str, line: str, bot: str | None, came: tuple[str | None, bool], case: str | None = None
    ) -> None:
        """One of the platform's own lines (in English, said in the family's language), read aloud
        first for a family who has voice notes on, and kept in the conversation log."""
        told = _say(line, self.store.family_language(sender))
        for body in self._aloud(sender, line):
            self._send(sender, body)
        self._send(sender, {"type": "text", "text": {"body": told}})
        self._keep(sender, bot, came, [Reply("note", told)], case)

    def _case_of(self, bot: str, sender: str) -> str | None:
        """The case the family is on with this chatbot, as it says (its optional `case_of`)."""
        if not callable(case_of := getattr(self.bots[bot], "case_of", None)):
            return None
        try:
            return self._run(bot, case_of, sender)
        except Exception:
            log.exception("a chatbot's case could not be read", extra={"bot": bot})
            return None

    def _keep(
        self, sender: str, bot: str | None, came: tuple[str | None, bool], sent: list, case: str | None = None
    ) -> None:
        """What the platform itself told the family (the menu, a stopped or "not available" line),
        in the conversation log, with what came in, under `case` if it is about one."""
        exchange = Exchange(came[0], tuple(sent), case=case, typed=came[1], as_seen=False, attach=False)
        chatlog.keep(self.store, self.channel, sender, exchange, programme=bot,
                     require_enrolment=self.require_enrolment)  # fmt: skip

    def _bot_alerts(self, sender: str, bot: str) -> None:
        """The alerts a plugged-in chatbot raises after answering (its optional `alerts` hook,
        src/shalamar/cases.py), on its own threads within its time limit: each filed under its
        programme for that programme's staff, linked to its case, and in the Audit Log by case
        number and programme. A hook that fails is logged; the family has had its answer."""
        hook = getattr(self.bots[bot], "alerts", None)
        if not callable(hook):
            return
        d = self.described[bot]
        try:
            raised = self._threads[bot].submit(hook, sender).result(timeout=d.time_limit) or []
        except Exception:
            log.exception("a chatbot's alerts could not be read", extra={"family": masked(sender), "bot": bot})
            return
        from shalamar import cases

        for a in raised:
            ref = str(a.get("ref") or "") if isinstance(a, dict) else ""
            title = str(a.get("title") or "").strip() if isinstance(a, dict) else ""
            if not ref or not title or a.get("level") not in ("bad", "warn"):
                log.error("a chatbot alert was not in the shape", extra={"bot": bot})
                continue
            number = cases.number_of(self.store, bot, ref)
            new = self.store.add_alert(
                "bot_alert",
                title[:200],
                level=a["level"],
                detail=str(a.get("detail") or "")[:500],
                sender_id=sender,
                programme=bot,
                case_ref=number,
                key=f"bot_alert:{bot}:{ref}:{title[:80]}",
            )
            if new:
                self.store.audit("bot_alert", channel=self.channel, sender_id=sender, detail=f"{number} {bot}")

    def _failed(
        self, sender: str, bot: str, kind: str, title: str, came: tuple[str | None, bool] = (None, False)
    ) -> None:
        """Staff of that chatbot alerted, linked to the case the family is on if it says (its
        optional `case_of`), and the family told the platform's "not available" line (kept in the
        conversation log with what came in)."""
        self.states.failed(bot, ANSWER)
        case = self._case_of(bot, sender)
        alert_programmes(
            self.store,
            [bot],
            kind,
            title,
            level="bad",
            sender_id=sender,
            key=f"{kind}:{sender}:{self._now():%Y-%m-%dT%H}",
            **case_fields(self.store, bot, case),
        )
        self._tell(sender, NOT_AVAILABLE, bot, came)

    def _items(
        self, sender: str, bot: str, items: list, token: str = "", sent: list[int] | None = None, about: str = "",
        reply: Waiting | None = None, case: str | None = None,
    ) -> bool:  # fmt: skip
        """A chatbot's messages in its order (items.render); False if any did not go. A picture,
        clip or voice note that cannot be uploaded is left out, never the words. A message that
        cannot be sent at all (an unknown kind, no words, a voice note with no file, words too long
        even as numbered text) is logged and staff of that programme are alerted, never dropped
        unnoticed; the rest still go. A choice sent as numbered text is remembered for the
        family's next message, and staff are alerted. `about`: the medicine reminder these are, which
        WhatsApp gives back if it later reports that one did not arrive (whatsapp.failed_later).
        `reply`: the kept reply they are, whose place is noted as each goes. One that does not go is shown
        as such on its case (`case`, or the reply's)."""
        case = case or (reply.case if reply else None)
        language = self.store.family_language(sender)

        def shown(words: str) -> str:
            said = translation.say(words, language)
            return translation.right_to_left(said) if languages.right_to_left(language) else said

        went = True
        voiced = False  # the chatbot sent its own voice note since the last words
        start = reply.sent if reply else 0
        for n, item in enumerate(items[start:], start):
            if reply and went and n > start:  # after one that did not go, a restart begins at that one
                self.store.reply_reached(reply.kept, n)
            kind = getattr(item, "kind", None)
            if kind in ("text", "choice"):
                if not voiced:
                    # Read aloud, for a parent who cannot read, unless the chatbot already sent its
                    # own voice note for these words (pictures in between included). Only the words
                    # decide whether the message went: a voice note refused costs nothing more.
                    for body in self._aloud(sender, getattr(item, "text", "")):
                        self._send(sender, body)
                voiced = False
            elif kind == "voice":
                voiced = True
            if language is None and kind in ("text", "choice") and item.text:
                # No language chosen yet: the words in English and then Urdu (its buttons stay as
                # they are, within WhatsApp's 20 characters).
                item = replace(item, text=_say(item.text, None))
            out = render(item, token, self._upload, shown)
            if isinstance(out, str):
                log.error(
                    "a chatbot reply could not be sent", extra={"family": masked(sender), "bot": bot, "problem": out}
                )
                self.store.add_alert(
                    "bad_reply",
                    BROKEN_ITEM,
                    level="bad",
                    detail=f"{self.described[bot].name} chatbot: {out}",
                    sender_id=sender,
                    programme=bot,
                )
                self._not_sent(sender, bot, item, "it could not be sent as it was written", case)
                went = False
                continue
            if out.numbered is not None:
                log.error(
                    "a choice went as numbered text: more buttons than WhatsApp allows",
                    extra={"family": masked(sender), "bot": bot},
                )
                self.numbered[sender] = out.numbered
            elif getattr(item, "kind", None) == "choice":
                self.numbered.pop(sender, None)  # a newer question: its buttons answer it
            arrived = True
            for body in out.bodies:
                aloud = body.get("type") == "audio"  # a voice note never decides it
                if known := about or (f"{REPLY}{reply.kept}:{n}" if reply and not aloud else ""):
                    body = {**body, "biz_opaque_callback_data": known}
                ok = self._send(sender, body) is not False
                arrived = (ok or aloud) and arrived
                if sent is not None and ok:
                    sent.append(1)  # one of the chatbot's own messages went
            if not arrived:
                self._not_sent(sender, bot, item, "WhatsApp did not accept it", case)
            went = arrived and went
        return went

    def _not_sent(self, sender: str, bot: str, item: Any, why: str, case: str | None) -> None:
        """An item that never reached the family, for its case page."""
        if case:
            self.store.log_not_sent(self.channel, sender, words_of(item), why, case_ref=case, programme=bot)

    # ------------------------------------------------------------------
    def outbox(self, bot: str) -> Outbox:
        """What a chatbot's scheduled round sends through."""
        return Outbox(self, bot)

    def run_round(self, bot: str, now: datetime | None = None) -> list[str]:
        """One scheduled round of this chatbot (its `due`), on the calling thread. None while it is
        paused for every family: nothing is sent until it is back on."""
        due = getattr(self.bots[bot], "due", None)
        if not callable(due) or self.store.paused(bot):
            return []
        return list(due(now or self._now(), self.outbox(bot)))

    def run_rounds(self, every: float = ROUND) -> list[Any]:
        """Each chatbot's scheduled round, and its medicine reminders, every `every` seconds, each on a
        thread of its own: one round at a time, and one that is slow or fails never holds up another
        (a chatbot whose own round fails still has its reminders sent). A round that fails is logged
        and tried again at the next. They end when `stopping` is set."""

        def rounds(bot: str, what: str, run: Callable[[str], list[str]]) -> None:
            failures = 0
            while not self.stopping.is_set():
                started = time.monotonic()
                try:
                    for line in run(bot):
                        log.info("scheduled", extra={"bot": bot, "detail": line})
                    failures = 0
                except Exception:
                    log.exception("a chatbot's scheduled round failed", extra={"bot": bot})
                    failures += 1
                self._round_went(bot, what, failures)
                self._round_took(bot, time.monotonic() - started)
                self.stopping.wait(every)

        started = []
        for bot in self.bots:
            jobs = [("due", self.run_round)] if callable(getattr(self.bots[bot], "due", None)) else []
            jobs += [("reminders", self.run_reminders)] if self.described[bot].reminders else []
            for what, run in jobs:
                worker = threading.Thread(target=rounds, args=(bot, what, run), name=f"{what}-{bot}", daemon=True)
                worker.start()
                started.append(worker)
        return started

    def _round_went(self, bot: str, what: str, failures: int) -> None:
        """After each of a chatbot's rounds (`what`: "due" or "reminders"), how many have failed one after
        another: at ROUND_FAILS its staff and administrators are told, once an hour while it goes on."""
        if not failures:
            self.states.worked(bot, f"{ROUNDS}:{what}")
        if failures < ROUND_FAILS:
            return
        self.states.failed(bot, f"{ROUNDS}:{what}")
        try:
            alert_programmes(
                self.store,
                [bot],
                "round_failed",
                ROUND_FAILED.format(name=self.described[bot].name),
                level="bad",
                key=f"round_failed:{bot}:{self._now():%Y-%m-%dT%H}",
            )
        except Exception:  # the next round tries again
            log.exception("a failing round could not be alerted", extra={"bot": bot})

    def _round_took(self, bot: str, seconds: float) -> None:
        """A round that ran over ROUND_SLOW: its staff are told, once an hour, that check-ins and
        reminders may be late. (A round is never cut off: that could send a message twice.)"""
        if seconds < ROUND_SLOW:
            return
        log.warning("a chatbot's scheduled round was slow", extra={"bot": bot, "seconds": round(seconds)})
        alert_programmes(
            self.store,
            [bot],
            "round_slow",
            ROUND_TOO_SLOW.format(name=self.described[bot].name),
            level="warn",
            key=f"round_slow:{bot}:{self._now():%Y-%m-%dT%H}",
        )


class Outbox:
    """What a chatbot's scheduled round sends through (Bot.due): its messages, with its state on
    their buttons, in the family's language; the family's own lock; WhatsApp's approved template."""

    def __init__(self, router: Router, bot: str) -> None:
        self._router, self._bot = router, bot

    def send(self, patient: str, items: list | Callable[[], list]) -> bool:
        """These messages to this number; False if any did not go (staff are alerted). Given a function
        that makes them, what it changes ("the check-in was asked") is saved with them, so that neither
        is kept without the other if the service stops: it runs on the chatbot's own threads, within its
        time limit. Never to a
        number staff have withdrawn from this programme's study, nor while staff have the family: stopped,
        paused for every family, or a doctor talking with them (False, and nothing is sent)."""
        r = self._router
        if r.staff_have(patient, self._bot):
            log.info("not sent: staff have this family", extra={"family": masked(patient), "bot": self._bot})
            return False
        if r.require_enrolment and r.store.consent(patient, self._bot) == "withdrawn":
            log.info("not sent: withdrawn from the study", extra={"family": masked(patient), "bot": self._bot})
            return False
        bot = r.bots[self._bot]
        state, case_of = getattr(bot, "tap_state", None), getattr(bot, "case_of", None)

        def work() -> Waiting:
            made = items() if callable(items) else items
            token = str(state(patient) or "") if callable(state) else ""
            return r._to_send(patient, self._bot, made, token, case_of(patient) if callable(case_of) else None)

        return r._deliver(patient, r._saved(self._bot, work))

    def keep(self, patient: str, exchange: Exchange) -> None:
        """An exchange of its round (a reminder sent, a check-in) in the conversation log."""
        r = self._router
        chatlog.keep(r.store, r.channel, patient, exchange, programme=self._bot, require_enrolment=r.require_enrolment)

    def lock(self, patient: str) -> AbstractContextManager:
        """The number's own lock, held while a round starts something with the family, so a message
        from them waits for it."""
        return self._router._lock(patient)

    @property
    def template(self) -> Callable[[str, str], None] | None:
        """`template(number, words)`: WhatsApp's approved template with these words, for a family
        that last wrote more than 24 hours ago (raises if it did not go); None if there is none."""
        return self._router._template


STALE_TAP = "(tapped an answer to an earlier question)"
OPENED = "(chose {name} from the menu)"


def _answer(
    bot: Bot, sender: str, tapped: str | None, text: str | None, what: str, message_id: str | None
) -> tuple[Any, tuple[str | None, bool]]:
    """A chatbot's answer to one message (run on its own threads), with what came in to keep
    (and whether it is the family's own words). A button tapped on a question the family has moved
    past (WhatsApp leaves every button tappable for ever): its `stale_tap`, if it tells its states
    apart (items.py), checked before anything is handled. A message it cannot open: its
    `unreadable`, if it has it. Else `handle`."""
    state, stale = getattr(bot, "tap_state", None), getattr(bot, "stale_tap", None)
    if tapped is not None and callable(state) and callable(stale) and tapped != state(sender):
        log.info("a button from an earlier question was tapped", extra={"family": masked(sender)})
        return stale(sender), (STALE_TAP, False)
    unreadable = getattr(bot, "unreadable", None)
    if text is None and callable(unreadable):
        return unreadable(sender, what), (f"({what})", False)
    return bot.handle(sender, text or "", message_id=message_id), (
        (text, True) if text is not None else (f"({what})", False)
    )


def _opening(bot: Bot, sender: str, picked: str | None) -> tuple[Any, tuple[str | None, bool]]:
    """A chatbot opened (run on its own threads), with what to keep for it: that it was picked from
    the menu (`picked`, its name), or nothing (opened as its consent was agreed, which sign-up
    keeps)."""
    return bot.open(sender), ((OPENED.format(name=picked), False) if picked else (None, False))


def unpack(bot: Any, answer: Any) -> tuple[list, tuple[Exchange, ...] | None]:
    """A chatbot's answer as the items to send (the platform's `Reply` objects laid out by its
    `reply_items`), and the exchanges it gives to keep (None: it gives none, so the platform keeps
    what came in and the answer)."""
    replies, kept = (list(answer.replies), tuple(answer.kept)) if isinstance(answer, Answer) else (list(answer), None)
    if any(isinstance(r, Reply) for r in replies):
        layout = getattr(bot, "reply_items", None)
        replies = layout(replies) if callable(layout) else to_items(replies)
    return replies, kept


def _came(text: str | None, message: dict) -> tuple[str | None, bool]:
    """What came in, to keep: the family's words, or what it was ("(sent a voice note)")."""
    return (text, True) if text is not None else (f"({chatlog.unread(message)})", False)


def case_fields(store: Any, programme: str, case: str | None) -> dict:
    """An alert's link to a chatbot's case: its case number (src/shalamar/cases.py)."""
    if not case:
        return {}
    from shalamar import cases

    return {"case_ref": cases.number_of(store, programme, case)}


def tap_of(message: dict) -> str | None:
    """The state a tapped button was sent for (items.tagged), or None: a typed message, or a button
    sent without one."""
    if message.get("type") != "interactive":
        return None
    block = message.get("interactive", {})
    reply = block.get("button_reply") or block.get("list_reply") or {}
    return split_tap(reply.get("id") or "")[0]


_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
