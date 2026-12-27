"""What one message changes is saved together, or not at all (src/shalamar/store/one_save.py); a
chatbot's late answer is dropped, but never its urgent alerts.

    uv run pytest tests/features/test_one_save.py
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import replace

import pytest
from platform_phone import PHONE, Phone
from standin import SAMPLE, StandIn

from shalamar.items import Item
from shalamar.router import COULD_NOT_ANSWER, NOT_AVAILABLE, TOO_SLOW
from shalamar.store import PlatformStore
from shalamar.store.one_save import GivenUp, Save


@pytest.fixture
def store(tmp_path):
    with PlatformStore(tmp_path / "platform.db") as made:
        yield made


def languages(store) -> int:
    """How many families' languages are kept, as another connection sees it."""
    seen = []
    look = threading.Thread(target=lambda: seen.append(
        store.db.execute("SELECT COUNT(*) FROM family_language").fetchone()[0]))  # fmt: skip
    look.start()
    look.join()
    return seen[0]


def test_kept_together_at_the_end(check, store):
    with store.saving():
        store.set_family_language("923000000001", "en")
        store.set_family_language("923000000002", "ur")
        check("nothing yet", languages(store), 0)
    check("then all of it", languages(store), 2)
    store.set_family_language("923000000003", "en")
    check("outside a save, at once", languages(store), 3)


def test_a_failure_keeps_nothing(check, store):
    with pytest.raises(RuntimeError), store.saving():
        store.set_family_language("923000000001", "en")
        raise RuntimeError("broke")
    check("nothing", languages(store), 0)


def test_one_inside_another_is_part_of_it(check, store):
    with pytest.raises(RuntimeError), store.saving():
        with store.saving():
            store.set_family_language("923000000001", "en")
        raise RuntimeError("broke")
    check("undone with it", languages(store), 0)


def test_a_part_undone_on_its_own(check, store):
    def put(number):
        store.db.execute("INSERT INTO family_language (phone, language, chosen_at) VALUES (?, 'en', '')", (number,))

    with store.saving():
        put("1")
        with pytest.raises(RuntimeError), store.db:
            put("2")
            raise RuntimeError("broke")
        with store.db:
            put("3")
    kept = [r["phone"] for r in store.db.execute("SELECT phone FROM family_language ORDER BY phone")]
    check("only that part", kept, ["1", "3"])


def test_dropped_from_another_thread(check, store):
    save, wrote, go_on, ended = Save(), threading.Event(), threading.Event(), []

    def work():
        try:
            with store.saving(save):
                store.set_family_language("923000000001", "en")
                wrote.set()
                go_on.wait(5)
                store.set_family_language("923000000002", "en")
        except GivenUp:
            ended.append("given up")
        store.set_family_language("923000000003", "en")  # its connection is good for the next message

    worker = threading.Thread(target=work)
    worker.start()
    wrote.wait(5)
    check("dropped", save.drop(), True)
    store.set_family_language("923000000009", "en")  # no longer held up
    go_on.set()
    worker.join(5)
    check("the work goes no further", ended, ["given up"])
    kept = [r["phone"] for r in store.db.execute("SELECT phone FROM family_language ORDER BY phone")]
    check("nothing of it kept", kept, ["923000000003", "923000000009"])


def test_dropped_at_once_while_the_database_is_busy(check, store):
    """The family is told in time: it does not wait for whoever is holding the database."""
    save, ended = Save(), []
    asked = threading.Event()

    def work():
        try:
            with store.saving(save):
                asked.set()
                store.set_family_language("923000000001", "en")
        except (GivenUp, sqlite3.OperationalError):
            ended.append("given up")

    other = sqlite3.connect(store.path)
    other.execute("BEGIN IMMEDIATE")
    worker = threading.Thread(target=work)
    worker.start()
    asked.wait(5)
    time.sleep(0.2)
    began = time.monotonic()
    check("dropped", save.drop(), True)
    check("without waiting", time.monotonic() - began < 0.5, True)
    other.rollback()
    other.close()
    worker.join(5)
    check("the work goes no further", (ended, languages(store)), (["given up"], 0))


def test_too_late_to_drop(check, store):
    save = Save()
    with store.saving(save):
        store.set_family_language("923000000001", "en")
    check("it was kept", (save.drop(), languages(store)), (False, 1))


class Keeps(StandIn):
    """A chatbot that keeps what it is told in the platform's database, then may be slow or fail."""

    store = None
    hold = threading.Event()
    late = broken = False

    def handle(self, patient, text=None, *, message_id=None):
        self.store.set_family_language(patient, "ur")
        for level in ("bad", "warn"):
            self.store.add_alert("test", f"{level} alert", level=level, sender_id=patient, programme="sample",
                                 key=f"{level}:{text}")  # fmt: skip
        if self.late:
            self.hold.wait(5)
        if self.broken:
            raise RuntimeError("broke")
        self.store.set_family_language(patient, "ur")
        return [Item("text", "answered")]


@pytest.fixture
def phone(tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch, [replace(SAMPLE, time_limit=0.5)])
    phone.ready({"sample"})
    bot = Keeps(phone.router.described["sample"])
    bot.store, bot.hold = phone.store, threading.Event()
    phone.router.bots["sample"] = bot
    phone.bot = bot
    return phone


def kept(phone) -> tuple:
    alerts = [r["title"] for r in phone.store.db.execute("SELECT title FROM alert ORDER BY id")]
    return phone.store.family_language(PHONE), alerts


def test_an_answer_in_time_is_kept(check, phone):
    phone.say("hello")
    check("kept", kept(phone), ("ur", ["bad alert", "warn alert"]))


def test_a_late_answer_is_dropped(check, phone):
    phone.bot.late = True
    check("the family is told", phone.say("hello"), [NOT_AVAILABLE])
    phone.bot.hold.set()
    phone.router._threads["sample"].shutdown()  # the late work has ended
    check(
        "nothing is kept but the urgent alert, and staff are asked to phone",
        kept(phone),
        ("en", ["bad alert", TOO_SLOW.format(name="Sample")]),
    )
    said = [(r["direction"], r["text"]) for r in phone.store.db.execute("SELECT direction, text FROM message")]
    check("the log shows what happened", said, [("in", "hello"), ("out", NOT_AVAILABLE)])


def test_an_answer_that_fails_is_dropped(check, phone):
    phone.bot.broken = True
    check("the family is told", phone.say("hello"), [NOT_AVAILABLE])
    check("nothing else is kept", kept(phone), ("en", ["bad alert", COULD_NOT_ANSWER]))
