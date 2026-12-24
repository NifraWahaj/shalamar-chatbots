"""A hospital notice to one chatbot's families: who receives it, who may send it, and who sees that
it was sent. Two stand-in chatbots (standin.py); every rule is asked of the server.

    uv run pytest tests/features/test_announce_one_chatbot.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from shalamar import accounts, announcements, codes, web

V2 = "/api/v2/announcements"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}
BOTH, SAMPLE_ONLY, OTHER_ONLY = "923001110001", "923001110002", "923001110003"
TO_SAMPLE = {"audience": "programme", "programme": "sample"}
TO_ALL = {"audience": "all"}


def family(store, phone: str, *programmes: str, accepted: tuple[str, ...] | None = None) -> None:
    store.enrol(phone, "", "", "2099-01-01T00:00:00+00:00", by="test", programmes=set(programmes))
    store.grant_access(phone)
    for programme in programmes if accepted is None else accepted:
        codes.issue(store, programme, phone, phone, by="desk")
        store.accept_code(programme, phone)
    store.log_message("whatsapp", phone, "in", text="hi")
    store.db.execute("UPDATE message SET at='2099-01-01T00:00:00+00:00' WHERE sender_id=?", (phone,))
    store.db.commit()


@pytest.fixture
def desk(phone, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    store = phone.store
    app = web.create_app(store, chatbots=phone.loaded, frontend_dist=dist)
    for username, works in (("sample", ["sample"]), ("other", ["other"]), ("both", ["sample", "other"])):
        accounts.create(store, BOSS, username, username, ["communications"], PW, works_in=works)
    accounts.create(store, BOSS, "admin", "Admin", ["system_admin", "communications"], PW, works_in=["sample"])
    family(store, BOTH, "sample", "other")
    family(store, SAMPLE_ONLY, "sample")
    family(store, OTHER_ONLY, "other")

    def signed_in(username: str) -> TestClient:
        c = TestClient(app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    def got() -> list[str]:
        return sorted(q["sender_id"] for q in store.take_outbox("whatsapp"))

    return store, signed_in, got


def _reasons(client: TestClient, body: dict) -> dict[str, int]:
    return {b["status"]: b["count"] for b in client.post(V2 + "/preview", json=body).json()["breakdown"]}


def test_only_that_chatbots_families_receive_it(check, desk):
    _store, signed_in, got = desk
    out = signed_in("sample").post(V2, json={**TO_SAMPLE, "text": "Clinic closed on Friday."})
    check("sent", (out.status_code, out.json()["total"], out.json()["sent"]), (201, 2, 2))
    check("to its families, and no one else's", got(), [BOTH, SAMPLE_ONLY])
    signed_in("both").post(V2, json={**TO_ALL, "text": "Holiday on Monday."})
    check("to all families: one each, also with two chatbots", got(), [BOTH, SAMPLE_ONLY, OTHER_ONLY])


def test_whom_it_skips(check, desk):
    store, signed_in, got = desk
    c = signed_in("both")
    store.hold(store.household_for("phone", BOTH), "sample", by="doctor", note="")
    check("that chatbot stopped, though the other runs", _reasons(c, TO_SAMPLE), {"stopped": 1, "sent": 1})
    check(
        "the other chatbot's notice still reaches them", _reasons(c, {**TO_SAMPLE, "programme": "other"}), {"sent": 2}
    )
    check("and so does one to all families", _reasons(c, TO_ALL), {"sent": 3})
    for answer in ("withdrawn", "declined"):
        store.set_consent(SAMPLE_ONLY, "sample", answer)
        check(answer, _reasons(c, TO_SAMPLE), {"stopped": 1, "not_taking_part": 1})
    family(store, "923001110004", "sample", "other", accepted=("other",))
    check("its code not accepted yet", _reasons(c, TO_SAMPLE)["not_signed_in"], 1)
    c.post(V2, json={**TO_SAMPLE, "text": "Clinic closed on Friday."})
    check("none of them is sent it", got(), [])


def test_nothing_goes_while_it_is_paused(check, desk):
    store, signed_in, got = desk
    c = signed_in("both")
    store.pause("sample", by="admin", reason="maintenance")
    refused = c.post(V2, json={**TO_SAMPLE, "text": "Closed."})
    check("refused, and says why", (refused.status_code, "Sample chatbot is paused" in refused.text), (400, True))
    check("the other's goes", c.post(V2, json={**TO_SAMPLE, "programme": "other", "text": "Open."}).status_code, 201)
    got()
    store.pause("other", by="admin", reason="maintenance")
    check("each paused on its own: none to all", c.post(V2, json={**TO_ALL, "text": "Closed."}).status_code, 400)
    check("nothing was sent", got(), [])


def test_who_may_send_is_decided_by_the_server(check, desk):
    store, signed_in, got = desk
    c = signed_in("sample")
    choices = c.get(V2 + "/recipients").json()
    check(
        "offered their chatbot alone",
        (choices["all_families"], [p["id"] for p in choices["programmes"]]),
        (False, ["sample"]),
    )
    check("and no family's name or number", sorted(choices), ["all_families", "programmes"])
    for path, text in ((V2 + "/preview", {}), (V2, {"text": "Hello."})):
        theirs = c.post(path, json={"audience": "programme", "programme": "other", **text})
        nobody = c.post(path, json={"audience": "programme", "programme": "nothing", **text})
        check("another chatbot is refused", theirs.status_code, 400)
        check("in the words for one that does not exist", theirs.json(), nobody.json())
        check(
            "all families are refused", c.post(path, json={**TO_ALL, **text}).json()["error"], announcements.NOT_EVERY
        )
        family_ = c.post(path, json={"audience": "family", "family": OTHER_ONLY, **text})
        unknown = c.post(path, json={"audience": "family", "family": "923009999999", **text})
        check("so is another chatbot's family", (family_.status_code, family_.json()), (400, unknown.json()))
    check("nothing was sent", (got(), store.announcements()), ([], []))
    for username in ("both", "admin"):
        choices = signed_in(username).get(V2 + "/recipients").json()
        check(f"{username} may send to all", (choices["all_families"], len(choices["programmes"])), (True, 2))


def test_the_history_shows_who_each_was_for(check, desk):
    _store, signed_in, _got = desk
    c = signed_in("both")
    c.post(V2, json={**TO_ALL, "text": "One"})
    c.post(V2, json={**TO_SAMPLE, "text": "Two"})
    c.post(V2, json={**TO_SAMPLE, "programme": "other", "text": "Three"})
    c.post(V2, json={"audience": "family", "family": OTHER_ONLY, "text": "Four"})

    def seen(username: str) -> list[str]:
        return [f"{r['text']}: {r['audience_label']}" for r in signed_in(username).get(V2).json()]

    all_, sample, other = "One: All registered families", "Two: Families of Sample", "Three: Families of Other"
    check(
        "staff of both see every one", seen("both"), [f"Four: One family (...{OTHER_ONLY[-4:]})", other, sample, all_]
    )
    check("staff of one: theirs, and those to all", seen("sample"), [sample, all_])
    check("a notice to one family: its chatbot's staff", len(seen("other")), 3)
