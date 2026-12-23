"""The staff pages for any chatbot, through the platform alone with stand-in chatbots (standin.py):
the case list and case page, the shared case actions, alerts, pausing for everyone, the Audit Log
and removing a family.

    uv run pytest tests/features/test_shared_staff_pages.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import SAMPLE

from shalamar import accounts, audit_log, numbers, plug, web

V2 = "/api/v2"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}


@pytest.fixture
def portal(phone, tmp_path):
    """The staff pages on the family's database, with the stand-ins; the family talking to Sample."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=dist)
    for username, works in (("dr.sample", ["sample"]), ("dr.other", ["other"])):
        out = accounts.create(phone.store, BOSS, username, username, ["doctor"], PW, job_title="medical_officer",
                              works_in=works)  # fmt: skip
        assert out.get("ok"), out
    accounts.create(phone.store, BOSS, "admin", "Admin", ["system_admin"], PW, works_in=["sample", "other"])
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("chest pain")

    def signed_in(username: str) -> TestClient:
        c = TestClient(app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    return phone, app, signed_in


def test_the_case_list_shows_only_what_the_platform_makes(check, portal):
    _phone, _app, signed_in = portal
    rows = signed_in("dr.sample").get(V2 + "/cases").json()
    check("its case, by its own prefix", [r["id"] for r in rows], ["S-0001"])
    row = rows[0]
    check("initials, last four digits, colour and its label", (row["child"], row["who"], row["colour"], row["outcome_label"]),
          ("Z.T.", "•••" + PHONE[-4:], "pink", "Go to emergency"))  # fmt: skip
    check("no words of the chatbot's in the list", "chest pain" in " ".join(str(v) for v in row.values()), False)
    check("staff of another programme see none", signed_in("dr.other").get(V2 + "/cases").json(), [])


def test_the_case_page_in_the_shared_shape(check, portal):
    phone, app, signed_in = portal
    c = signed_in("dr.sample")
    got = c.get(V2 + "/cases/S-0001")
    check("opens", (got.status_code, got.json()["sections"][0]["heading"]), (200, "What it heard"))
    check("another programme's staff get 404", signed_in("dr.other").get(V2 + "/cases/S-0001").status_code, 404)
    rows = audit_log.rows(phone.store, app.state.calls)
    check("opening it is in the Audit Log by number and programme",
          [r["detail"] for r in rows if r["action"] == "case_viewed"], ["Opened case S-0001 (Sample)"])  # fmt: skip


def test_the_shared_case_actions(check, portal):
    phone, app, signed_in = portal
    c = signed_in("dr.sample")
    check("stop, with an agreed message", c.post(V2 + "/cases/S-0001/stop", json={"message": "call"}).status_code, 200)
    check("the family is told in its chatbot's words", [q["text"] for q in phone.store.take_outbox("whatsapp")],
          [SAMPLE.stopped_line, "Shalamar staff will call you."])  # fmt: skip
    before = list(phone.bots["sample"].seen[PHONE])
    check("a stopped family is told again, in its words", phone.say("are you there"), [SAMPLE.stopped_line])
    check("and the chatbot is not given it", phone.bots["sample"].seen[PHONE], before)
    check("resume", c.post(V2 + "/cases/S-0001/resume", json={}).status_code, 200)
    check("told it is back", [q["text"] for q in phone.store.take_outbox("whatsapp")], [SAMPLE.resumed_line])
    check("take", c.post(V2 + "/cases/S-0001/assignment/take", json={}).status_code, 200)
    check("review", c.post(V2 + "/cases/S-0001/assignment/review", json={"note": "seen"}).status_code, 200)
    words = sorted(r["detail"] for r in audit_log.rows(phone.store, app.state.calls)
                   if r["action"] in ("case_taken", "case_reviewed"))  # fmt: skip
    check("in the Audit Log by number and programme", words,
          ["Marked case S-0001 reviewed (Sample): seen", "Took case S-0001 (Sample)"])  # fmt: skip


def test_alerts_go_to_their_programmes_staff(check, portal):
    _phone, _app, signed_in = portal
    titles = [a["title"] for a in signed_in("dr.sample").get(V2 + "/alerts").json()["alerts"]]
    check("its staff see it", "Red outcome: phone the family" in titles, True)
    others = [a["title"] for a in signed_in("dr.other").get(V2 + "/alerts").json()["alerts"]]
    check("another programme's do not", "Red outcome: phone the family" in others, False)
    alert = next(a for a in signed_in("dr.sample").get(V2 + "/alerts").json()["alerts"] if a["kind"] == "bot_alert")
    check("it links to its case", alert["case"], "S-0001")


def test_pausing_for_everyone(check, portal):
    phone, _app, signed_in = portal
    c = signed_in("admin")
    check("paused", c.post(V2 + "/system/pause", json={"reason": "maintenance", "note": ""}).status_code, 200)
    check("System status says so", bool(c.get(V2 + "/system/status").json()["pause"]["paused"]), True)
    check("back on", c.delete(V2 + "/system/pause").status_code, 200)
    acts = [r["action"] for r in phone.store.db.execute("SELECT action FROM audit")]
    check("both in the Audit Log", ("paused_all" in acts, "resumed_all" in acts), (True, True))


def test_removing_a_family(check, portal):
    phone, _app, _signed_in = portal
    out = numbers.remove_family(phone.store, {"username": "admin", "name": "Admin"}, PHONE)
    check("removed", out.get("ok"), True)
    left = {t: phone.store.db.execute(f"SELECT COUNT(*) FROM {t} WHERE phone=?", (PHONE,)).fetchone()[0]  # noqa: S608
            for t in ("enrolment", "consent", "route", "household_phone")}  # fmt: skip
    check("its registration, consent and routing are gone", left, dict.fromkeys(left, 0))
    check("its messages too", phone.store.db.execute("SELECT COUNT(*) FROM message").fetchone()[0], 0)
    rows = audit_log.rows(phone.store, plug.Calls(phone.loaded))
    forgotten = next(r for r in rows if r["action"] == "family_forgotten")
    check("the Audit Log keeps the removal, by a removed family", forgotten["family"], audit_log.REMOVED_FAMILY)
    check("and stays sealed", phone.store.verify_audit()["ok"], True)
