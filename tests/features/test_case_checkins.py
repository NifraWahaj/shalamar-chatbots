"""Check-ins of any chatbot on its case page, "Check in now", and what a chatbot's scheduled round
may send while staff have the family (src/shalamar/cases.py, api_v2.py, router.Outbox).

    uv run pytest tests/features/test_case_checkins.py
"""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import OTHER, SAMPLE

from shalamar import accounts, plug, programmes, web
from shalamar.items import Item

PASSWORD = "a-long-test-password"
ASKS = replace(
    SAMPLE, checkin_results=(plug.Outcome("worse", "Worse", "orange"), plug.Outcome("better", "Better", "green"))
)
NOW = "/api/v2/cases/S-0001/checkin-now"


def _signed_in(app, store, username: str, works: list[str], role: str = "doctor") -> TestClient:
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(store, boss, username, username, [role], PASSWORD, job_title="medical_officer", works_in=works)
    c = TestClient(app)
    assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
    return c


def _due(status: str = "scheduled", **more) -> dict:
    return {"status": status, "due_at": "2026-12-25T09:00:00+00:00", **more}


def _with_checkins(bot, checkins: list) -> list[str]:
    """The stand-in, keeping check-ins; the cases it is asked to check in on now."""
    plain, asked = bot.case, []

    def now(ref: str) -> None:
        if not any(c.get("status") == "scheduled" for c in checkins if isinstance(c, dict)):
            raise plug.Refused("Nothing is waiting.")
        asked.append(ref)

    bot.case = lambda ref: {**plain(ref), "checkins": checkins}
    bot.checkin_now = now
    return asked


def test_a_chatbots_check_ins(check, phone, tmp_path, monkeypatch):
    monkeypatch.setattr(programmes, "described", lambda: (ASKS, OTHER))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    phone.ready({"sample", "other"})
    bot = phone.bots["sample"]
    bot.seen[PHONE] = ["a sore arm"]
    checkins: list = [
        _due("answered", answered_at="2026-12-25T10:00:00+00:00", outcome="better",
             answers=[{"question": "Better?", "answer": "Yes"}]),
        _due("answered", outcome="worse"), _due("answered", outcome="gone"), _due("nonsense"), "not one", _due(),
    ]  # fmt: skip
    asked = _with_checkins(bot, checkins)
    mine = _signed_in(app, phone.store, "dr.sample", ["sample"])
    mine.get("/api/v2/cases")
    page = mine.get("/api/v2/cases/S-0001").json()
    check("each, in order; one not in the shape left out", [c["status"] for c in page["checkins"]],
          ["answered", "answered", "answered", "scheduled"])  # fmt: skip
    came = [c["outcome"] and (c["outcome"]["label"], c["outcome"]["colour"]) for c in page["checkins"]]
    check("what it came to; one it does not declare is not shown", came,
          [("Better", "green"), ("Worse", "orange"), None, None])  # fmt: skip
    check("what the family answered", page["checkins"][0]["answers"], [{"question": "Better?", "answer": "Yes"}])
    check("one is waiting: it can be sent now", page["can_check_in"], True)

    check("sent now", (mine.post(NOW, json={}).status_code, asked), (200, ["c-7901"]))
    entry = phone.store.db.execute("SELECT detail, actor FROM audit WHERE action='checkin_brought_forward'").fetchall()
    check("recorded, by case number and programme", [tuple(r) for r in entry], [("S-0001 sample", "dr.sample")])
    other = _signed_in(app, phone.store, "dr.other", ["other"])
    desk = _signed_in(app, phone.store, "desk", ["sample"], "registration_officer")
    check("not for another programme's staff, nor one who may not act on cases",
          (other.post(NOW, json={}).status_code, desk.post(NOW, json={}).status_code, asked), (404, 403, ["c-7901"]))  # fmt: skip

    checkins.pop()
    res = mine.post(NOW, json={})
    check("none waiting: refused in the chatbot's words", (res.status_code, res.json()["error"]),
          (400, "Nothing is waiting."))  # fmt: skip
    check("and no button for it", mine.get("/api/v2/cases/S-0001").json()["can_check_in"], False)
    checkins.append(_due())
    mine.post("/api/v2/cases/S-0001/stop", json={})
    check("nor while the chatbot is stopped for the family",
          mine.get("/api/v2/cases/S-0001").json()["can_check_in"], False)  # fmt: skip
    check("nor if it is asked for anyway", (mine.post(NOW, json={}).status_code, asked), (400, ["c-7901"]))

    def broken(ref):
        raise RuntimeError("broke")

    mine.post("/api/v2/cases/S-0001/resume", json={})
    bot.checkin_now = broken
    check("a chatbot that fails is said to", mine.post(NOW, json={}).status_code, 503)
    del bot.checkin_now
    check("one that has no such button", (mine.post(NOW, json={}).status_code,
          mine.get("/api/v2/cases/S-0001").json()["can_check_in"]), (404, False))  # fmt: skip


def test_no_scheduled_message_while_staff_have_the_family(check, phone):
    """A chatbot that forgets to look: the platform does not send for it."""
    phone.ready({"sample"})
    store, box = phone.store, phone.router.outbox("sample")
    home = store.family_of("whatsapp", PHONE)

    def sends() -> tuple[bool, int]:
        before = len(phone.got)
        return box.send(PHONE, [Item("text", "How is it now?")]), len(phone.got) - before

    check("sent", sends(), (True, 1))
    store.hold(home, "sample", by="Dr Test")
    check("not while the chatbot is stopped for the family", sends(), (False, 0))
    store.release(home, "sample")
    store.pause(by="Dr Test", reason="test")
    check("nor while it is paused for every family", sends(), (False, 0))
    store.end_pause()
    check("sent again once it is back on", sends(), (True, 1))
    store.set_doctor("whatsapp", PHONE, "Dr Test", "2099-01-01T00:00:00+00:00")
    check("nor while a doctor is talking with them", sends(), (False, 0))
