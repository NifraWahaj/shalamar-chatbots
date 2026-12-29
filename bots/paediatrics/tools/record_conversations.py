"""
Whole conversations, recorded word for word: every WhatsApp message a family receives, in order, with
its buttons, pictures and voice notes, and what is kept afterwards (answers, results, check-ins,
alerts, the Audit Log). Each is played in English and in Urdu, through the platform as the shared
number runs it, by a family and a child who do not exist.

    uv run python bots/paediatrics/tools/record_conversations.py            -> show what changed
    uv run python bots/paediatrics/tools/record_conversations.py --update   -> save the current ones

tests/test_recorded_conversations.py fails when any line differs. That is not a judgement that the new
words are wrong - only that something changed. After an intended change, read the difference, then save
the new recordings with --update.
"""

from __future__ import annotations

import contextlib
import difflib
import os
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("CHATBOTS", "shalamar_paediatrics.bot")
os.environ.setdefault("TRIAGE_DB", str(Path(tempfile.mkdtemp()) / "recorded.db"))

from shalamar import plug, staff_actions, whatsapp
from shalamar_paediatrics.bot import DESCRIPTION, PaediatricBot
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import PaediatricStore, Place, SQLiteStore

FOLDER = Path(__file__).resolve().parents[1] / "tests" / "data" / "conversations"
LANGUAGES = ("en", "ur")  # the languages these conversations are written in
PHONE = "923000005150"
DOCTOR = "Dr. Test"
DESK = {"name": "Desk", "username": "desk"}
DAYS_OLD = 800  # 2 years and 2 months, whatever day it is played
ENGINE = Engine()

# What the family types, in each language.
WORDS = {
    "yes": ("yes", "جی ہاں"),
    "no": ("no", "نہیں"),
    "not sure": ("not sure", "پتہ نہیں"),
    "hello": ("hello", "السلام علیکم"),
    "thanks": ("thanks", "شکریہ"),
    "go back": ("go back", "واپس"),
    "start again": ("start again", "دوبارہ شروع"),
    "voice off": ("voice off", "آواز بند"),
    "voice on": ("voice on", "آواز آن"),
    "cough": ("she has a cough", "اسے کھانسی ہے"),
    "fever": ("she has had fever for 2 days", "اسے 2 دن سے بخار ہے"),
    "loose motions": ("she has loose motions", "اسے دست لگے ہیں"),
    "unwell": ("my child is unwell", "میرے بچے کی طبیعت خراب ہے"),
    "not breathing": ("she is not breathing", "وہ سانس نہیں لے رہی"),
    "swallowed": ("she drank kerosene", "اس نے مٹی کا تیل پی لیا"),
    "cannot come": ("I can't get there", "میں وہاں نہیں پہنچ سکتی"),
    "rubbish": ("purple bicycle", "جامنی سائیکل"),
    "other bot": ("my car will not start", "میری گاڑی خراب ہے"),
}


class Family:
    """One registered family on the shared number, and the transcript of what passes."""

    def __init__(self, folder: Path, language: str, children: tuple[str, ...] = ("Sana",)) -> None:
        self.language = language
        self.lines: list[str] = []
        self.n = 0
        self.last: dict = {}
        self.conv = Conversation(ENGINE, SQLiteStore(folder / "recorded.db"), True)
        self.store = self.conv.store
        loaded = plug.Loaded("shalamar_paediatrics.bot", DESCRIPTION, PaediatricBot(self.conv, "whatsapp"))
        self.calls = plug.Calls([loaded])
        self.router = whatsapp.make_router(self.store.platform, [loaded], require_enrolment=True)
        self.router._send = self._received
        self.router._upload = lambda path: path.name
        born = (datetime.now(UTC) - timedelta(days=DAYS_OLD)).date().isoformat()
        out = registration.register(self.store, DESK, PHONE, "", [{"name": c, "dob": born, "mr": ""} for c in children])
        self.codes = [c["code"] for c in out["codes"]]
        self.store.take_outbox("whatsapp", PHONE)

    # ---- the family ----------------------------------------------------------------------------
    def say(self, words: str) -> None:
        """Typed: one of WORDS in the family's language, or the words as given."""
        pair = WORDS.get(words)
        self._send(pair[LANGUAGES.index(self.language)] if pair else words)

    def tap(self, option: int, on: dict | None = None) -> None:
        """A tap on the nth button (or list row) of the last choice, or of an earlier message (`on`)."""
        action = (on or self.last)["interactive"]["action"]
        rows = [b["reply"] for b in action.get("buttons", [])] or [
            r for s in action.get("sections", []) for r in s["rows"]
        ]
        row = rows[option - 1]
        self._line(f"> [taps] {row['title']}")
        self._message({"type": "interactive", "interactive": {"type": "button_reply", "button_reply": dict(row)}})

    def voice_note(self) -> None:
        self._line("> (a voice note)")
        self._message({"type": "audio", "audio": {"id": "1"}})

    def _send(self, text: str) -> None:
        shown = "<code>" if text in self.codes else text
        self._line(f"> {shown}")
        self._message({"type": "text", "text": {"body": text}})

    def _message(self, message: dict) -> None:
        self.n += 1
        whatsapp.handle_message(self.router, {"from": PHONE, "id": f"in{self.n}", **message})
        self._outbox()

    # ---- what happens around them --------------------------------------------------------------
    def later(self, hours: float) -> None:
        """Time passes: the family's place in the check, and their check-ins, are that much older."""
        shift = f"-{round(hours * 3600)} seconds"
        for sql in OLDER:
            self.store.db.execute(sql, (shift,))
        self.store.db.commit()
        self._line(f"-- {hours:g} hours later")

    def round(self) -> None:
        """The chatbot's scheduled round: check-ins due, families gone quiet."""
        self._line("-- the scheduled round")
        done = self.router.run_round("paediatrics")
        for d in done:
            self._line(f"   {d.partition(' ')[2]}")

    def staff(self, what: str, act: Callable[..., dict], **kwargs) -> None:
        """Something staff do about this family's latest check."""
        from shalamar import cases

        self._line(f"-- staff: {what}")
        aid = self.store.db.execute("SELECT id FROM assessment ORDER BY rowid DESC LIMIT 1").fetchone()["id"]
        case = cases.resolve(self.store, self.calls, aid)
        if case is None:
            raise ValueError("no check has begun")
        out = act(self.store, case, cases.reach(self.store, self.calls, case), **kwargs)
        if "error" in out:
            raise ValueError(out["error"])
        self._outbox()

    def pause(self, on: bool) -> None:
        self._line(f"-- staff: {'pause' if on else 'resume'} the chatbot for everyone")
        if on:
            staff_actions.pause_everyone(self.store, "maintenance", "Admin")
        else:
            staff_actions.resume_everyone(self.store, "Admin", self.case_of)
        self._outbox()

    def case_of(self, number: str, programme: str | None) -> tuple[str, str | None]:
        from shalamar import cases

        return cases.case_of(self.store, self.calls, number, programme)

    # ---- a check answered to its end -----------------------------------------------------------
    def state(self) -> Place:
        return self.store.get_conversation("whatsapp", PHONE) or {}

    def sign_up(self) -> None:
        """The code of every child, the language, yes to voice notes, the consent, and yes to the study."""
        for code in self.codes:
            self._send(code)
        self.tap(LANGUAGES.index(self.language) + 1)
        self.tap(1)
        self.tap(1)
        self.tap(1)

    def opened(self, words: str) -> None:
        """A check begun about the one child, described in these words."""
        self.sign_up()
        self.tap(1)
        self.say(words)
        if self.state()["stage"] == "harm_check":
            self.say("no")

    def answer(self, present: dict | None = None, *, until: str = "") -> None:
        """Every question answered, in taps where there are buttons: `present` gives the signs the child
        has (a number, or None for not sure); the rest are absent. Stops before the question `until`."""
        present = present or {}
        if unknown := set(present) - set(ENGINE.signs):
            raise ValueError(f"signs the rulebook does not have: {unknown}")
        for _ in range(80):
            state = self.state()
            if state["stage"] == "immunisation":
                self.tap(1)
                continue
            if state["stage"] != "asking" or (until and state["pending"] == until):
                return
            sign = str(state["pending"])
            spec = ENGINE.signs[sign]
            if sign in present and present[sign] is None:
                self.say("not sure")
            elif spec.get("unit") == "temperature" and sign not in present:
                self.say("no")  # no thermometer
            elif spec["type"] == "number":
                self.say(str(present.get(sign, 30 if sign == "breaths_per_minute" else 2)))
            else:
                said_yes = bool(present.get(sign)) == (spec.get("polarity", "yes") == "yes")
                self.say("yes" if said_yes else "no")
        raise AssertionError("the check did not finish")

    # ---- the transcript ------------------------------------------------------------------------
    def _outbox(self) -> None:
        for row in self.store.take_outbox("whatsapp", PHONE):
            self._line(f"< [from the staff pages] {row['text']}")

    def _received(self, _to: str, body: dict) -> bool:
        kind = body["type"]
        if kind == "text":
            self._line(f"< {body['text']['body']}")
        elif kind == "interactive":
            self.last = body
            block = body["interactive"]
            action = block["action"]
            header = block.get("header") or {}
            if header:
                shown = header.get("text") or (header.get(header["type"]) or {}).get("id")
                self._line(f"< [{header['type']} above] {shown}")
            self._line(f"< {block['body']['text']}")
            for b in action.get("buttons", []):
                self._line(f"    [{b['reply']['id'].partition('.')[2]}] {b['reply']['title']}")
            for section in action.get("sections", []):
                self._line(f"    ({action['button']})")
                for r in section["rows"]:
                    more = f" - {r['description']}" if r.get("description") else ""
                    self._line(f"    [{r['id'].partition('.')[2]}] {r['title']}{more}")
        else:
            block = body[kind]
            caption = f" {block['caption']}" if block.get("caption") else ""
            self._line(f"< ({kind} {block.get('id')}){caption}")
        return True

    def _line(self, text: str) -> None:
        self.lines.append(text)

    def transcript(self) -> str:
        return _steady("\n".join([*self.lines, "", *self._kept()]) + "\n", self.store)

    def _kept(self) -> Iterator[str]:
        """What is on record afterwards, in the order it was kept."""
        for title, sql in KEPT.items():
            yield f"== {title}"
            for row in self.store.db.execute(sql):
                yield "   " + " | ".join("" if v is None else str(v).replace("\n", " / ") for v in row)


OLDER = [
    "UPDATE conversation SET updated_at = strftime('%Y-%m-%dT%H:%M:%S+00:00', updated_at, ?)",
    "UPDATE checkin SET due_at = strftime('%Y-%m-%dT%H:%M:%S+00:00', due_at, ?1), sent_at = strftime('%Y-%m-%dT%H:%M:%S+00:00', sent_at, ?1)",
]
KEPT = {
    "place in the conversation": "SELECT stage, pending, paused_stage, pending_change, retried FROM conversation",
    "checks": "SELECT id, state, colour, action, escalated, parent_words FROM assessment ORDER BY rowid",
    "answers": "SELECT assessment_id, name, value, source, evidence FROM fact ORDER BY rowid",
    "findings": "SELECT assessment_id, name, colour, certain, reason, confidence, weak_signs FROM finding ORDER BY rowid",
    "check-ins": "SELECT assessment_id, status, questions, answers, outcome, note FROM checkin ORDER BY rowid",
    "alerts": "SELECT kind, level, title, detail, programme, case_ref, key FROM alert ORDER BY id",
    "messages": "SELECT direction, kind, case_ref, programme, substr(text, 1, 60), data FROM message ORDER BY id",
    "Audit Log": "SELECT action, subject, detail, actor FROM audit ORDER BY id",
}

_DAY = r"(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs)?|Fri|Satur|Sat|Sun)(?:day)?"
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_STEADY = [
    (re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(?:\+00:00|Z)?"), "<time>"),
    (re.compile(r"\d{4}-\d\d-\d\d"), "<date>"),
    (re.compile(rf"\b{_DAY},? \d{{1,2}} {_MONTH}(?: \d{{4}})?"), "<day>"),
    (re.compile(rf"\b\d{{1,2}} {_MONTH}(?: \d{{4}})?"), "<day>"),
]


IDS = {
    "check": "SELECT id FROM assessment ORDER BY rowid",
    "child": "SELECT id FROM child ORDER BY rowid",
    "family": "SELECT id FROM household ORDER BY rowid",
    "check-in": "SELECT id FROM checkin ORDER BY rowid",
}


def _steady(text: str, store: PaediatricStore) -> str:
    """The transcript without what differs each time it is played: ids (numbered as they come), times."""
    for name, sql in IDS.items():
        for i, row in enumerate(store.db.execute(sql).fetchall(), 1):
            text = text.replace(row["id"], f"<{name} {i}>")
    for pattern, shown in _STEADY:
        text = pattern.sub(shown, text)
    return text


# ---- the conversations ---------------------------------------------------------------------------
def home_care(f: Family) -> None:
    f.sign_up()
    f.tap(1)
    f.say("cough")
    f.answer({"cough_or_difficult_breathing": True})
    f.say("thanks")
    f.say("hello")


def seen_today(f: Family) -> None:
    f.opened("cough")
    f.answer({"cough_or_difficult_breathing": True, "breaths_per_minute": 46})


def fever_and_loose_motions(f: Family) -> None:
    f.opened("fever")
    f.answer({"fever": True, "diarrhoea": True, "drinking_eagerly_thirsty": True, "restless_irritable": True})


def emergency_answered(f: Family) -> None:
    f.opened("cough")
    f.answer({"unable_to_drink": True})
    f.say("cannot come")


def emergency_typed(f: Family) -> None:
    f.opened("cough")
    f.say("yes")
    f.say("not breathing")
    f.say("hello")


def something_harmful(f: Family) -> None:
    f.sign_up()
    f.tap(1)
    f.say("unwell")
    f.say("unwell")
    f.say("swallowed")


def unsure(f: Family) -> None:
    f.opened("cough")
    f.answer({"cough_or_difficult_breathing": True, "chest_indrawing": None, "breaths_per_minute": None})


def unclear_answers(f: Family) -> None:
    f.sign_up()
    f.say("rubbish")
    f.tap(1)
    f.say("other bot")
    f.say("cough")
    if f.state()["stage"] == "harm_check":
        f.say("no")
    first = f.last
    f.say("rubbish")
    f.say("rubbish")
    f.voice_note()
    f.say("yes")
    f.say("go back")
    f.say("yes")
    f.tap(1, on=first)
    f.say("start again")


def two_children(f: Family) -> None:
    f.sign_up()
    f.say("yes")
    f.tap(2)
    f.say("cough")
    f.answer({"runny_nose": True})


def voice_and_language(f: Family) -> None:
    f.opened("cough")
    f.say("voice off")
    f.say("yes")
    f.say("voice on")
    f.say("English" if f.language == "ur" else "Urdu")
    f.say("no")


def left_before_choosing(f: Family) -> None:
    f.sign_up()
    f.later(8)
    f.say("hello")
    f.say("rubbish")
    f.tap(1)
    f.tap(1)


def left_before_describing(f: Family) -> None:
    f.sign_up()
    f.tap(1)
    f.later(8)
    f.say("hello")
    f.tap(1)
    f.say("cough")


def left_at_harm(f: Family) -> None:
    f.sign_up()
    f.tap(1)
    f.say("unwell")
    f.say("unwell")
    f.later(8)
    f.say("hello")
    f.tap(1)
    f.say("no")


def left_mid_check(f: Family) -> None:
    f.opened("cough")
    f.say("yes")
    f.later(1)
    f.round()
    f.later(8)
    f.say("hello")
    f.tap(1)
    f.say("no")
    f.later(8)
    f.say("hello")
    f.tap(2)


def checkin_better(f: Family) -> None:
    f.opened("cough")
    f.answer({"cough_or_difficult_breathing": True})
    f.later(24 * 6)
    f.round()
    _answer_checkin(f, improved=True)


def checkin_worse(f: Family) -> None:
    f.opened("cough")
    f.answer({"cough_or_difficult_breathing": True})
    f.later(24 * 6)
    f.round()
    f.say("rubbish")
    _answer_checkin(f, improved=False)


def checkin_unanswered(f: Family) -> None:
    f.opened("cough")
    f.answer({"cough_or_difficult_breathing": True})
    f.later(24 * 6)
    f.round()
    f.later(30)
    f.round()


def _answer_checkin(f: Family, *, improved: bool) -> None:
    for _ in range(10):
        if f.state()["stage"] != "checkin":
            return
        c = f.store.get_checkin((f.state()["pending"] or "").split(":")[1])
        if c is None:
            raise ValueError("the check-in is not on record")
        question = c["questions"][len(c["answers"])]
        f.say("yes" if (question["improved_if"] == "yes") == improved else "no")


def stopped_by_staff(f: Family) -> None:
    f.opened("cough")
    f.staff("stop the chatbot for this family", staff_actions.stop, described=DESCRIPTION, message_id="come_today")
    f.say("yes")
    f.say("not breathing")
    f.staff("turn it back on", staff_actions.resume, described=DESCRIPTION, case_of=f.case_of)
    f.say("yes")


def paused_for_everyone(f: Family) -> None:
    f.opened("cough")
    f.pause(True)
    f.say("yes")
    f.say("not breathing")
    f.pause(False)
    f.say("yes")


def doctor_chat(f: Family) -> None:
    f.opened("cough")
    f.staff("a doctor writes", staff_actions.doctor_message, text="Is she feeding today?", by=DOCTOR)
    f.say("yes")
    f.say("no")
    f.voice_note()
    f.say("not breathing")
    f.staff("the doctor ends the chat", staff_actions.doctor_end, by=DOCTOR)
    f.say("yes")
    f.say("yes")


ONE = ("Sana",)
CONVERSATIONS: dict[str, tuple[Callable[[Family], None], tuple[str, ...]]] = {
    play.__name__: (play, children)
    for play, children in (
        (home_care, ONE), (seen_today, ONE), (fever_and_loose_motions, ONE), (emergency_answered, ONE),
        (emergency_typed, ONE), (something_harmful, ONE), (unsure, ONE), (unclear_answers, ONE),
        (two_children, ("Sana", "Ali")), (voice_and_language, ONE), (left_before_choosing, ("Sana", "Ali")),
        (left_before_describing, ONE), (left_at_harm, ONE), (left_mid_check, ONE), (checkin_better, ONE),
        (checkin_worse, ONE), (checkin_unanswered, ONE), (stopped_by_staff, ONE), (paused_for_everyone, ONE),
        (doctor_chat, ONE),
    )
}  # fmt: skip


def played(name: str, language: str) -> str:
    """This conversation as it goes now."""
    play, children = CONVERSATIONS[name]
    with tempfile.TemporaryDirectory() as folder:
        family = Family(Path(folder), language, children)
        with contextlib.closing(family.store):
            play(family)
            return family.transcript()


def saved(name: str, language: str) -> Path:
    return FOLDER / f"{name}.{language}.txt"


def difference(name: str, language: str) -> list[str]:
    """The lines that differ from the recording, as a patch; none when it is the same."""
    path = saved(name, language)
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = difflib.unified_diff(before.splitlines(), played(name, language).splitlines(), "recorded", "now", n=2)
    return [line.rstrip("\n") for line in lines]


def main() -> int:
    update = "--update" in sys.argv[1:]
    changed = 0
    for name in CONVERSATIONS:
        for language in LANGUAGES:
            if update:
                FOLDER.mkdir(parents=True, exist_ok=True)
                saved(name, language).write_text(played(name, language), encoding="utf-8")
            elif lines := difference(name, language):
                changed += 1
                print(f"\n{name} ({language})", *lines, sep="\n")
    print("Saved." if update else f"{changed} of {len(CONVERSATIONS) * len(LANGUAGES)} conversations changed.")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
