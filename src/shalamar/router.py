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

Every chatbot's answer is a list of plug items (src/shalamar/items.py), which the router sends; the
paediatric chatbot's and sign-up's `Reply` objects are made into items first
(src/shalamar/paediatric_items.py). A choice that had to go as numbered text is remembered for that
number: its next message, if it is one of those numbers, is taken as a tap on that option.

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

from shalamar import chatlog, paediatric_items, urdu, voice
from shalamar.conversation import Conversation, Reply
from shalamar.items import render, split_tap
from shalamar.logs import masked
from shalamar.paediatric_description import DESCRIPTION as PAEDIATRIC
from shalamar.paths import ROOT
from shalamar.plug import Description, LeftOut
from shalamar.reply_items import to_items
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


class Bot(Protocol):
    """A plugged-in chatbot. Its answers are lists of plug items (src/shalamar/items.py). It may
    also give `tap_state(patient) -> str` (the state its question is in) and `stale_tap(patient) ->
    list` (its answer to a tap on an earlier question's button); see items.py."""

    def handle(self, patient: str, text: str | None = None, *, message_id: str | None = None) -> list: ...
    def open(self, patient: str) -> list: ...
    def finished(self, patient: str) -> bool: ...


# Staff alerts (agreed with Nifra, 22 Dec 2026).
BROKEN_ITEM = "A chatbot reply could not be sent to a family: please check their chat"
NUMBERED = "A chatbot question did not fit WhatsApp's buttons and went as numbered text: please check their chat"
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
        send: Callable[[str, dict], object],
        upload: Callable[[Path], str | None],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`plugged`: the chatbots loaded beside the paediatric one, each with its description
        (plug.load); `left_out`: those that could not be, of which staff are told. `send` sends one
        WhatsApp message body (False if it did not go); `upload` gives Meta's id for a file."""
        self.conv, self.store, self.channel = conv, conv.store, channel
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
        # A choice sent as numbered text, per number: what each number answers (items.Sent).
        self.numbered: dict[str, dict[str, dict]] = {}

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
        message, text = self._numbered_answer(sender, message, text)
        if (replies := self.signup.gate(self.channel, sender, text, chatlog.unread(message))) is not None:
            self.send_replies(sender, replies)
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
        talking_to = (self.store.route(sender) or {}).get("bot")
        if talking_to in self.bots and self._staff_have_it(sender, talking_to, message, text):
            return
        if self.conv.awaits_reply(self.channel, sender):
            self.answering[sender] = PAEDIATRICS
            self._paediatrics(message, text)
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

    def send_replies(
        self, sender: str, replies: list[Reply], *, token: str | None = None, generic: bool = False
    ) -> bool:
        """`Reply` objects (the paediatric chatbot's, or sign-up's) made into items and sent, with
        the paediatric conversation's state on their buttons. False if any message did not go."""
        if token is None:
            token = self.conv.tap_state(self.channel, sender)
        made = to_items(replies) if generic else paediatric_items.items(replies)
        return self._items(sender, PAEDIATRICS, made, token)

    def _paediatrics(self, message: dict, text: str | None) -> None:
        """One message for the paediatric chatbot, answered and sent.

        A button tapped on a question this family has already moved past: WhatsApp leaves every
        button tappable for ever, so without this an old tap is read as the answer to whatever is
        on screen now. Checked before anything is handled: the state here is the one the live
        question belongs to."""
        sender = message.get("from", "")
        tapped = tap_of(message)
        if tapped is not None and tapped != self.conv.tap_state(self.channel, sender):
            log.info("a button from an earlier question was tapped", extra={"family": masked(sender)})
            self.send_replies(sender, self.conv.stale_tap(self.channel, sender), token="")
            return
        self.send_replies(sender, self.conv.receive(self.channel, sender, text, chatlog.unread(message)))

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
        self.send_replies(sender, replies, generic=bot != PAEDIATRICS)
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
        if (
            language == "ur"
            and note
            and voice.reads_aloud(self.store, sender)
            and (media := self._upload(MEDIA / note))
        ):
            self._send(sender, {"type": "audio", "audio": {"id": media}})
        shown = list(self.described.values())
        lines = [_say(MENU, language), *(f"{i}. {_say(d.menu_line, language)}" for i, d in enumerate(shown, 1))]
        body = "\n".join([*lines, "", _say(BACK, language)])
        self._send(sender, {"type": "interactive", "interactive": self._choices(shown, body, language)})
        self.store.audit("menu_shown", channel=self.channel, sender_id=sender)

    @staticmethod
    def _choices(shown: list[Description], body: str, language: str | None) -> dict:
        """The menu's taps: a button each for up to 3 chatbots, else a list of up to 10. Nothing is
        cut: each chatbot's button and menu line were checked against WhatsApp's limits when it
        was loaded (plug.description_problem)."""
        said = language or "en"
        if len(shown) <= BUTTONS_MAX:
            buttons = [
                {"type": "reply", "reply": {"id": f"menu:{d.programme}", "title": urdu.say(d.button, said)}}
                for d in shown
            ]
            return {"type": "button", "body": {"text": body}, "action": {"buttons": buttons}}
        rows = [
            {
                "id": f"menu:{d.programme}",
                "title": urdu.say(d.button, said),
                "description": urdu.say(d.menu_line, said),
            }
            for d in shown[:ROWS_MAX]
        ]
        return {
            "type": "list",
            "body": {"text": body},
            "action": {"button": urdu.say(LIST_BUTTON, said), "sections": [{"rows": rows}]},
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
            self.send_replies(sender, self.conv.carry_on(self.channel, sender))
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        else:
            self._plugged(sender, bot, self.bots[bot].open, sender)

    def _to_bot(self, sender: str, bot: str, message: dict, text: str | None) -> None:
        self.answering[sender] = bot
        if self._signing(sender, bot, text, chatlog.unread(message)):
            return
        if bot == PAEDIATRICS:
            self._paediatrics(message, text)
            self._save(sender, bot, menu=False, finished=self._paediatrics_done(sender))
        elif not self._staff_have_it(sender, bot, message, text):
            one = self.bots[bot]
            self._plugged(sender, bot, _answer, one, sender, tap_of(message), text or "", message.get("id"))

    def _staff_have_it(self, sender: str, bot: str, message: dict, text: str | None) -> bool:
        """Staff have stopped the chatbot for this family, or a doctor is talking with them
        (src/shalamar/admin.py), while the family is with a plugged-in chatbot: the family's
        message is kept for staff and the chatbot is not given it. A stopped family is told, each
        time, in that chatbot's own words (as the paediatric chatbot tells its families). (The
        paediatric chatbot does this itself, and still answers an emergency; a plugged-in chatbot
        is not asked at all.)"""
        household = self.store.family_of(self.channel, sender)
        held = bool(household and self.store.held(household))
        doctor = self.store.doctor_active(self.channel, sender)
        if not held and not doctor:
            return False
        said = text if text is not None else f"({chatlog.unread(message)})"
        self.store.log_message(self.channel, sender, "in", kind="reply", text=said, data={"programme": bot})
        log.info("a message kept for staff", extra={"family": masked(sender), "bot": bot})
        line = self.described[bot].stopped_line
        if held and line:
            self._send(sender, {"type": "text", "text": {"body": _say(line, self.store.family_language(sender))}})
        return True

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
            token = ""
            if callable(state := getattr(self.bots[bot], "tap_state", None)):
                waiting = pool.submit(state, sender)
                token = str(waiting.result(timeout=d.time_limit) or "")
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
        self._items(sender, bot, items, token)
        self._save(sender, bot, menu=False, finished=finished)
        self._bot_alerts(sender, bot)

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

    def _items(self, sender: str, bot: str, items: list, token: str = "") -> bool:
        """A chatbot's messages in its order (items.render); False if any did not go. A picture,
        clip or voice note that cannot be uploaded is left out, never the words. A message that
        cannot be sent at all (an unknown kind, no words, a voice note with no file, words too long
        even as numbered text) is logged and staff of that programme are alerted, never dropped
        unnoticed; the rest still go. A choice sent as numbered text is remembered for the
        family's next message, and staff are alerted."""
        language = self.store.family_language(sender)

        def shown(words: str) -> str:
            return urdu.right_to_left(urdu.say(words, language)) if language == "ur" else words

        went = True
        for item in items:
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
                went = False
                continue
            if out.numbered is not None:
                log.warning("a choice went as numbered text", extra={"family": masked(sender), "bot": bot})
                self.store.add_alert(
                    "bad_reply",
                    NUMBERED,
                    level="bad",
                    detail=f"{self.described[bot].name} chatbot: {getattr(item, 'text', '')[:200]}",
                    sender_id=sender,
                    programme=bot,
                )
                self.numbered[sender] = out.numbered
            elif getattr(item, "kind", None) == "choice":
                self.numbered.pop(sender, None)  # a newer question: its buttons answer it
            for body in out.bodies:
                went = self._send(sender, body) is not False and went
        return went


def _answer(bot: Bot, sender: str, tapped: str | None, text: str, message_id: str | None) -> list:
    """A plugged-in chatbot's answer to one message (run on its own threads): to an earlier
    question's button, its `stale_tap`, if it tells its states apart (items.py); else `handle`."""
    state, stale = getattr(bot, "tap_state", None), getattr(bot, "stale_tap", None)
    if tapped is not None and callable(state) and callable(stale) and tapped != state(sender):
        return list(stale(sender))
    return bot.handle(sender, text, message_id=message_id)


def tap_of(message: dict) -> str | None:
    """The state a tapped button was sent for (items.tagged), or None: a typed message, or a button
    sent without one."""
    if message.get("type") != "interactive":
        return None
    block = message.get("interactive", {})
    reply = block.get("button_reply") or block.get("list_reply") or {}
    return split_tap(reply.get("id") or "")[0]


_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
