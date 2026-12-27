"""One message, one save: the service stopped at any point while a message is answered leaves the
family's check exactly as it was, never an emergency result without its alert.

    uv run pytest bots/paediatrics/tests/features/test_one_save.py
"""

import pytest

import record_conversations as recorded
from shalamar.store.one_save import OneSave
from shalamar_paediatrics.conversation.turn import Turn


class Stopped(BaseException):
    """The service stopped, there and then."""


def everything(store) -> list[str]:
    return list(store.db.iterdump())


def stopped_at_every_point(monkeypatch, family, answer) -> int:
    """`answer` a message, stopped before each of its statements in turn; how many there are. After
    each, what is on record is what was there before."""
    before, real = everything(family.store), OneSave.execute
    for n in range(1, 1000):
        count = 0

        def execute(self, *args, stop=n):
            nonlocal count
            count += 1
            if count == stop:
                raise Stopped
            return real(self, *args)

        monkeypatch.setattr(OneSave, "execute", execute)
        try:
            with family.store.saving():
                answer()
            return n - 1
        except Stopped:
            pass
        finally:
            monkeypatch.setattr(OneSave, "execute", real)
        assert everything(family.store) == before, f"something was kept when stopped before statement {n}"
    raise AssertionError("it never ended")


@pytest.mark.parametrize(
    ("until", "answer", "result"), [("palms_pale", "yes", None), ("unable_to_drink", "no", "pink")]
)
def test_stopped_at_any_point(check, monkeypatch, tmp_path, until, answer, result):
    family = recorded.Family(tmp_path, "en")
    family.opened("cough")
    family.answer(until=until)
    bot = family.router.bots["paediatrics"]
    points = stopped_at_every_point(monkeypatch, family, lambda: bot.handle(recorded.PHONE, answer))
    check("many places to stop", points > 10, True)
    rows = family.store.db.execute("SELECT colour FROM assessment").fetchall()
    check("then answered in full", [r["colour"] for r in rows], [result])
    alerts = [r["kind"] for r in family.store.db.execute("SELECT kind FROM alert")]
    check("an emergency always with its alert", alerts, ["emergency"] if result else [])
    family.store.close()


def test_an_emergency_answered_too_late_still_alerts_staff(check, monkeypatch, tmp_path):
    import threading
    from dataclasses import replace

    family = recorded.Family(tmp_path, "en")
    family.opened("cough")
    router, store, hold = family.router, family.store, threading.Event()
    router.described["paediatrics"] = replace(router.described["paediatrics"], time_limit=0.5)
    real = Turn.log
    monkeypatch.setattr(Turn, "log", lambda *a, **k: (hold.wait(5), real(*a, **k))[1])
    asked = family.state()
    family.say("no")  # not able to drink: an emergency
    hold.set()
    router._threads["paediatrics"].shutdown()
    check("the question stays open", family.state(), asked)
    check("no result", [r["state"] for r in store.db.execute("SELECT state FROM assessment")], ["active"])
    alerts = [(r["kind"], bool(r["case_ref"])) for r in store.db.execute("SELECT kind, case_ref FROM alert")]
    check("staff have both alerts, on the case", alerts, [("emergency", True), ("bot_slow", True)])
    store.close()
