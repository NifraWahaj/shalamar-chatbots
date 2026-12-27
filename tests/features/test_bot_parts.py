"""A chatbot's own parts of the staff pages (plug.Part): a tab on its cases, or a page in the menu. The
chatbot only fills them; the platform decides who may see and use them, and records it.

    uv run pytest tests/features/test_bot_parts.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import SAMPLE, StandIn

from shalamar import accounts, audit_log, plug, web

V2 = "/api/v2"
PW = "a-long-test-password-1"
BOSS = {"username": "boss", "name": "Boss", "roles": ["system_admin"]}
CASE = f"c-{PHONE[-4:]}"


@pytest.fixture
def portal(phone, tmp_path):
    """The staff pages with both stand-ins, and an account that works in each: the family is Sample's."""
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    for username, role, works in (
        ("dr.sample", "doctor", ["sample"]),
        ("dr.other", "doctor", ["other"]),
        ("viewer", "viewer", ["sample"]),
        ("desk", "registration_officer", ["sample"]),
        ("admin", "system_admin", ["sample", "other"]),
    ):
        out = accounts.create(
            phone.store, BOSS, username, username, [role], PW, job_title="medical_officer", works_in=works
        )
        assert out.get("ok"), out
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("hello")

    def signed_in(username: str) -> TestClient:
        c = TestClient(app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    number = signed_in("dr.sample").get(V2 + "/cases").json()[0]["id"]
    return phone, app, signed_in, f"{V2}/cases/{number}/parts/readings"


def test_each_account_is_offered_only_its_own_programmes_parts(check, portal):
    *_, signed_in, _url = portal

    def offered(who):
        return [(p["programme"], p["id"], p["can_act"]) for p in signed_in(who).get(V2 + "/parts").json()]

    check("a Sample doctor", offered("dr.sample"), [("sample", "readings", True), ("sample", "clinic", False)])
    check("an Other doctor", offered("dr.other"), [("other", "readings", True), ("other", "clinic", False)])
    check(
        "read-only staff may not act", offered("viewer"), [("sample", "readings", False), ("sample", "clinic", False)]
    )
    check("the front desk reads no cases", offered("desk"), [])
    check("an administrator's page", ("sample", "admin_only", False) in offered("admin"), True)


def test_the_tab_is_filled_for_its_own_case_alone(check, portal):
    phone, app, signed_in, url = portal
    check("not signed in", TestClient(app).get(url).status_code, 401)
    check("another programme's staff", signed_in("dr.other").get(url).status_code, 404)
    check("the front desk", signed_in("desk").get(url).status_code, 403)
    c = signed_in("dr.sample")
    check("its own case's id, and nothing else", c.get(url).json(), {"part": "readings", "ref": CASE, "notes": []})
    check("a part it never declared", c.get(url.replace("readings", "nothing")).status_code, 404)
    check("a menu page is not a tab", c.get(url.replace("readings", "clinic")).status_code, 404)
    rows = audit_log.rows(phone.store, app.state.calls)
    check(
        "reading it is opening the case",
        any(r["action"] == "case_viewed" and r["who"] == "dr.sample" for r in rows),
        True,
    )


def test_doing_something_on_it(check, portal):
    phone, app, signed_in, url = portal
    c = signed_in("dr.sample")
    refused = c.post(url, json={})
    check("the chatbot's own refusal", (refused.status_code, refused.json()["error"]), (400, "Write a note first."))
    check("done", c.post(url, json={"note": "seen"}).json(), {"notes": ["seen (dr.sample)"]})
    check("read-only staff cannot", signed_in("viewer").post(url, json={"note": "x"}).status_code, 403)
    check("a page with nothing to do on it", c.post(V2 + "/programmes/sample/parts/clinic", json={}).status_code, 404)
    used = [r["detail"] for r in audit_log.rows(phone.store, app.state.calls) if r["action"] == "part_used"]
    check("recorded once, when done", (len(used), used[0].endswith("(Sample): Readings")), (1, True))


def test_a_page_in_the_menu(check, portal):
    phone, app, signed_in, _ = portal
    url, page = V2 + "/programmes/sample/parts/clinic", "/pages/sample/clinic"
    c = signed_in("dr.sample")
    check("filled, about no case", c.get(url).json()["ref"], None)
    check("its address opens the app", c.get(page).status_code, 200)
    check("another programme's staff", signed_in("dr.other").get(url).status_code, 404)
    check("one their role may not open", (c.get(url.replace("clinic", "admin_only")).status_code,
                                          c.get("/pages/sample/admin_only").status_code), (403, 403))  # fmt: skip
    check(
        "an address nobody has",
        [c.get(p).status_code for p in ("/pages/sample/none", "/pages/none/clinic", "/pages/")],
        [404] * 3,
    )
    opened = [r["detail"] for r in audit_log.rows(phone.store, app.state.calls) if r["action"] == "part_viewed"]
    check("recorded", opened, ["Sample: Clinic list"])


def test_one_that_fails_takes_nothing_else_with_it(check, portal):
    phone, _app, signed_in, url = portal
    c = signed_in("dr.sample")
    phone.bots["sample"].crash = True
    check("said plainly", (c.get(url).status_code, "try again" in c.get(url).json()["error"]), (503, True))
    check("its case still opens", c.get(url.removesuffix("/parts/readings")).status_code, 200)
    phone.bots["sample"].crash = False
    phone.bots["sample"].staff_part = lambda *a: {"at": object()}
    check("an answer that is not plain data", c.get(url).status_code, 503)


def test_a_chatbots_own_routes_failing_do_not_stop_the_portal(check, phone):
    def broken(app):
        raise RuntimeError("no")

    phone.bots["sample"].staff_api = broken
    app = web.create_app(phone.store, chatbots=phone.loaded)
    check("it starts, and answers", TestClient(app).get(V2 + "/auth/me").status_code, 401)


@pytest.mark.parametrize(
    ("part", "why"),
    [
        (plug.Part("Bad id", "Readings"), "lower-case"),
        (plug.Part("readings", ""), "title"),
        (plug.Part("readings", "Readings", where="top"), "goes on one of"),
        (plug.Part("readings", "Readings", needs="fly"), "permission"),
        (plug.Part("readings", "Readings", needs=""), "needs to see it"),
    ],
)
def test_a_part_that_cannot_be_used_is_refused_when_loaded(check, part, why):
    check("refused", why in (plug.description_problem(replace(SAMPLE, parts=(part,))) or ""), True)


def test_parts_need_a_chatbot_that_fills_them(check):
    class Without(StandIn):
        staff_part = None

    check("refused", "staff_part" in (plug.bot_problem(Without(SAMPLE), SAMPLE) or ""), True)
    check("one that does", plug.bot_problem(StandIn(SAMPLE), SAMPLE), None)
