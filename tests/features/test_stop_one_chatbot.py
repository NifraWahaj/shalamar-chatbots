"""One chatbot stopped for a family, or paused for every family, while the others carry on; and all
of them at once. Played through the platform alone with two stand-in chatbots (standin.py).

    uv run pytest tests/features/test_stop_one_chatbot.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import SAMPLE

from shalamar import accounts, announcements, router, web

V2 = "/api/v2"
CASE = V2 + "/cases/S-0001"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}


@pytest.fixture
def desk(phone, tmp_path):
    """A family that uses both chatbots and is talking to Sample, and staff signed in by name."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=dist)
    for username, works in (("dr.sample", ["sample"]), ("dr.both", ["sample", "other"])):
        accounts.create(phone.store, BOSS, username, username, ["doctor"], PW, job_title="medical_officer",
                        works_in=works)  # fmt: skip
    accounts.create(phone.store, BOSS, "admin", "Admin", ["system_admin"], PW, works_in=["sample", "other"])
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")

    def signed_in(username: str) -> TestClient:
        c = TestClient(app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    signed_in("dr.both").get(V2 + "/cases")  # which numbers the case
    phone.told = lambda: [q["text"] for q in phone.store.take_outbox("whatsapp")]
    return phone, signed_in


def test_one_chatbot_stopped_leaves_the_other(check, desk):
    phone, signed_in = desk
    c = signed_in("dr.both")
    check("staff of both may stop either, its own first", c.get(CASE + "/chatbots").json(),
          [{"programme": "sample", "name": "Sample", "stopped": False},
           {"programme": "other", "name": "Other", "stopped": False}])  # fmt: skip
    check("staff of one see only that one", [b["name"] for b in signed_in("dr.sample").get(CASE + "/chatbots").json()],
          ["Sample"])  # fmt: skip
    c.post(CASE + "/stop", json={})
    check("told once", phone.told(), [SAMPLE.stopped_line])
    check("what they write to it is kept for staff", phone.say("hello?"), [SAMPLE.stopped_line])
    check("'1' is not a choice without the menu", phone.say("1"), [SAMPLE.stopped_line])
    check("'menu' still works", phone.say("menu")[0].startswith(router.MENU), True)
    check("the stopped one does not open", phone.say("1"), [SAMPLE.stopped_line])
    check("the other does", phone.say("2"), ["Other: first question"])
    check("and answers", phone.say("fine"), ["Other heard: fine"])
    check("only this one is stopped", [b["stopped"] for b in c.get(CASE + "/chatbots").json()], [True, False])
    check("its scheduled messages are refused", phone.router.staff_have(PHONE, "sample"), True)
    check("the other's are not", phone.router.staff_have(PHONE, "other"), False)
    c.post(CASE + "/resume", json={})
    check("told it is back", phone.told(), [SAMPLE.resumed_line])


def test_every_chatbot_of_a_family_stopped_and_resumed(check, desk):
    phone, signed_in = desk
    c = signed_in("dr.both")
    c.post(CASE + "/stop", json={"every": True})
    check("told once, not once for each", phone.told(), [SAMPLE.stopped_line])
    check("both stopped", [b["stopped"] for b in c.get(CASE + "/chatbots").json()], [True, True])
    check("'menu' leads nowhere, so it is kept too", phone.say("menu"), [SAMPLE.stopped_line])
    c.post(CASE + "/resume", json={})
    check("one resumed: the other stays stopped", [b["stopped"] for b in c.get(CASE + "/chatbots").json()],
          [False, True])  # fmt: skip
    phone.told()
    c.post(CASE + "/stop", json={"every": True})
    phone.told()
    c.post(CASE + "/resume", json={"every": True})
    check("both resumed, told once", phone.told(), [SAMPLE.resumed_line])
    check("both answer", [b["stopped"] for b in c.get(CASE + "/chatbots").json()], [False, False])
    detail = [r["detail"] for r in phone.store.db.execute("SELECT detail FROM audit WHERE action='staff_stopped'")]
    check("the Audit Log says which", detail[0].startswith("S-0001 and other by"), True)


def test_staff_of_one_chatbot_never_stop_another(check, desk):
    phone, signed_in = desk
    c = signed_in("dr.sample")
    c.post(CASE + "/stop", json={"every": True})
    home = phone.store.family_of("whatsapp", PHONE)
    check("only their own", (bool(phone.store.held(home, "sample")), phone.store.held(home, "other")), (True, None))
    check("asked without a programme: any of theirs", bool(phone.store.held(home)), True)


def test_a_doctors_chat_comes_before_the_menu(check, desk):
    phone, signed_in = desk
    signed_in("dr.both").post(CASE + "/stop", json={})
    phone.store.set_doctor("whatsapp", PHONE, "Dr A", "2099-01-01T00:00:00+00:00")
    check("the doctor gets every word", phone.say("menu"), [SAMPLE.stopped_line])


def test_one_chatbot_paused_for_every_family(check, desk):
    phone, signed_in = desk
    c = signed_in("admin")
    paused = c.post(V2 + "/system/pause", json={"reason": "clinical_rules", "programme": "sample"}).json()
    check("only that one", (paused["paused"], [bool(b["paused"]) for b in paused["chatbots"]]), (None, [True, False]))
    check("once", c.post(V2 + "/system/pause", json={"reason": "other", "note": "x", "programme": "sample"}).status_code,
          400)  # fmt: skip
    check("an unknown one is refused",
          c.post(V2 + "/system/pause", json={"reason": "maintenance", "programme": "nope"}).status_code, 400)  # fmt: skip
    check("System status is red", c.get(V2 + "/system/status").json()["state"], "fail")
    check("a family writing to it is told", phone.say("hello?")[0].startswith(router.NOT_AVAILABLE), True)
    phone.say("menu")
    check("it does not open", phone.say("1")[0].startswith(router.NOT_AVAILABLE), True)
    check("the other does", phone.say("2"), ["Other: first question"])
    check("no round of its own", phone.router.run_round("sample"), [])
    out = c.delete(V2 + "/system/pause", params={"programme": "sample"}).json()
    check("each family that wrote is told once", (out["told"], len(phone.told())), (1, 1))
    acts = [r["action"] for r in phone.store.db.execute("SELECT action FROM audit")]
    check("both in the Audit Log", ("paused_one" in acts, "resumed_one" in acts), (True, True))


def test_a_programme_lead_pauses_only_their_own_chatbots(check, desk):
    phone, signed_in = desk
    accounts.create(phone.store, BOSS, "lead", "Lead", ["programme_lead"], PW, works_in=["sample"])
    lead = signed_in("lead")
    pause = V2 + "/system/pause"

    def paused() -> list[str]:
        state = lead.get(V2 + "/system/status").json()["pause"]
        return [b["programme"] for b in state["chatbots"] if b["paused"]] + (["all"] if state["paused"] else [])

    check(
        "not another chatbot", lead.post(pause, json={"reason": "maintenance", "programme": "other"}).status_code, 403
    )
    check("nor every chatbot", lead.post(pause, json={"reason": "maintenance"}).status_code, 403)
    check("neither is paused", paused(), [])
    check("their own", lead.post(pause, json={"reason": "maintenance", "programme": "sample"}).status_code, 200)
    check("is", paused(), ["sample"])
    check("and back on", lead.delete(pause, params={"programme": "sample"}).status_code, 200)
    signed_in("admin").post(pause, json={"reason": "maintenance"})
    check("an administrator's pause of all is not theirs to end", lead.delete(pause).status_code, 403)
    check("it stays", paused(), ["all"])
    check(
        "a doctor pauses nothing", signed_in("dr.sample").post(pause, json={"reason": "maintenance"}).status_code, 403
    )


def test_a_pause_of_all_over_a_pause_of_one(check, desk):
    phone, signed_in = desk
    c = signed_in("admin")
    c.post(V2 + "/system/pause", json={"reason": "clinical_rules", "programme": "sample"})
    c.post(V2 + "/system/pause", json={"reason": "maintenance"})
    phone.say("hello?")
    out = c.delete(V2 + "/system/pause").json()
    check("still paused on its own: not told it is back", (out["told"], phone.told()), (0, []))
    check("nor answered", phone.say("hello?")[0].startswith(router.NOT_AVAILABLE), True)
    out = c.delete(V2 + "/system/pause", params={"programme": "sample"}).json()
    check("told when its own pause ends", (out["told"], len(phone.told())), (1, 1))
    check("and answered", phone.say("hello"), ["Sample heard: hello"])


def test_a_notice_reaches_a_family_with_one_chatbot_stopped(check, desk):
    phone, _ = desk
    home = phone.store.family_of("whatsapp", PHONE)
    phone.store.hold(home, "sample", by="x")
    check("one stopped", announcements._route(phone.store, PHONE, phone.clock)[1] == "stopped", False)
    phone.store.hold(home, "other", by="x")
    check("all stopped", announcements._route(phone.store, PHONE, phone.clock)[1], "stopped")
