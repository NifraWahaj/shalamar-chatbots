"""Registering people for any chatbot from the staff pages, and giving their codes, with stand-in
chatbots: one whose people the platform keeps, one that keeps its own, one with nothing to fill in.

    uv run pytest tests/features/test_registry_any_chatbot.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE, describe

from shalamar import access as acc
from shalamar import accounts, audit_log, plug, web
from shalamar.plug import Field, Registers

V2 = "/api/v2/registry"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}
MR = Field("mr", "MR number", "mr", required=False)
KEPT = replace(SAMPLE, registers=Registers(fields=(
    Field("name", "Name"), MR, Field("born", "Date of birth", "date", required=False),
    Field("kind", "Type", "choice", required=False, options=("Type 1", "Type 2")))))  # fmt: skip
OWN = replace(OTHER, registers=Registers("member", "members", True, (Field("name", "Name"), Field("hn", "MR", "mr"))))
BARE = describe("bare", "B", "Bare")
ZARA = {"name": "Zara Testname", "mr": "MR-1", "born": "1980-02-01", "kind": "Type 2"}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The staff pages with the three chatbots; `Other` keeps its own people."""
    phone = Phone(tmp_path, monkeypatch, (KEPT, OWN, BARE))
    own, kept = phone.bots["other"], {}

    def register_subject(number, values, by, confirmed):
        if values["name"] == "Twin" and not confirmed:
            twin = {"name": "Twin", "dob": None, "entered": "Twin", "family": "f", "numbers": []}
            return {"error": "Possibly registered.", "needs_confirm": True, "duplicate": [twin]}
        one = f"own-{len(kept)}"
        kept[one] = (number, dict(values))
        return {"id": one, "warnings": [f"kept by {by['username']}"]}

    def subjects(number):
        if own.crash:
            raise RuntimeError("broke")
        return [{"id": i, "values": v} for i, (n, v) in kept.items() if n == number]

    def edit_subject(one, values, by, confirmed):
        kept[one] = (kept[one][0], dict(values))
        return {"ok": True}

    own.register_subject, own.subjects, own.edit_subject = register_subject, subjects, edit_subject
    own.find_subjects = lambda words: [n for n, v in kept.values() if words.lower() in v["name"].lower()]
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=dist)

    def signed_in(username: str, works: list[str], role: str = "registration_officer") -> TestClient:
        out = accounts.create(phone.store, BOSS, username, username, [role], PW, works_in=works)
        assert out.get("ok"), out
        c = TestClient(app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    return phone, app, signed_in


def _add(c, programme: str, values: dict, phone: str = PHONE, **more):
    body = {"phone": phone, "programme": programme, "values": values, "agreed": True, **more}
    return c.post(V2 + "/people", json=body)


def _more(c, programme: str, values: dict, phone: str = PHONE, **more):
    """Someone more, on a number staff have opened."""
    return _add(c, programme, values, phone, to_existing=True, **more)


def _find(c, words: str = "") -> list[str]:
    return [n["phone"] for n in c.post(V2 + "/find", json={"words": words}).json()["numbers"]]


def _open(c, phone: str = PHONE) -> dict:
    return c.post(V2 + "/numbers/open", json={"phone": phone}).json()


def _on(page: dict, programme: str) -> dict:
    return next(p for p in page["programmes"] if p["programme"] == programme)


def test_a_new_number_and_its_code_opens_the_chatbot(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample"])
    check("only its own form", [f["programme"] for f in c.get(V2 + "/programmes").json()], ["sample"])
    out = _add(c, "sample", ZARA, "0300 0007901", relation="Mother")
    check("registered, with a code", (out.status_code, len(out.json()["code"])), (201, 6))
    phone.store.set_family_language(PHONE, "en")
    phone.say(out.json()["code"])
    check("the code lets the number in", acc.state_of(phone.store.enrolment(PHONE)), acc.ACTIVE)
    page = _open(c)
    check("the number", (page["registered"], page["relation"], page["elsewhere"]), (True, "Mother", False))
    check("its person, their code used", [(p["values"], p["code_state"]) for p in _on(page, "sample")["people"]],
          [(ZARA, "active")])  # fmt: skip


def test_nothing_without_the_tick(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample"])
    out = _add(c, "sample", ZARA, agreed=False)
    check("refused", (out.status_code, "agreed" in out.json()["error"]), (400, True))
    check("nothing kept", (phone.store.enrolment(PHONE), phone.store.people("sample", PHONE)), (None, []))


@pytest.mark.parametrize(
    ("values", "says"),
    [
        ({}, "Name"),
        ({"name": "Z", "born": "2999-01-01"}, "future"),
        ({"name": "Z", "born": "soon"}, "enter a date"),
        ({"name": "Z", "kind": "Type 9"}, "choose one"),
        ({"name": "Z" * 201}, "at most"),
        ({"name": "Z", "shoe": "9"}, "Not one of"),
    ],
)
def test_what_is_entered_is_checked(desk, values, says):
    phone, _app, signed_in = desk
    out = _add(signed_in("desk", ["sample"]), "sample", values)
    assert (out.status_code, says in out.json()["error"]) == (400, True), out.json()
    assert phone.store.enrolment(PHONE) is None


def test_one_person_or_several_and_an_mr_number_once(check, desk):
    _phone, _app, signed_in = desk
    c = signed_in("desk", ["sample", "other"])
    _add(c, "sample", ZARA)
    check("one on a number", "already has a patient" in _more(c, "sample", {"name": "B"}).json()["error"], True)
    taken = _add(c, "sample", {"name": "B", "mr": "mr-1"}, "923000007902")
    check("an MR number once", "already registered" in taken.json()["error"], True)
    check("several", [_more(c, "other", {"name": n, "hn": n}).status_code for n in "ab"], [201, 201])
    check("both listed", len(_on(_open(c), "other")["people"]), 2)


def test_a_second_chatbot_never_closes_the_first(check, desk):
    phone, _app, signed_in = desk
    phone.ready({"sample"})
    phone.say("hi")
    before = phone.say("hello")
    c = signed_in("desk", ["other"])
    page = _open(c)
    check("told only that there is another", (page["elsewhere"], [p["programme"] for p in page["programmes"]]),
          (True, ["other"]))  # fmt: skip
    check("not which", "Sample" in str(page) or "sample" in str(page), False)
    refused = _add(c, "other", {"name": "Zara", "hn": "5"})
    check("not until staff say it is the right number", refused.json()["error"],
          "This number already uses another Shalamar chatbot.")  # fmt: skip
    out = _more(c, "other", {"name": "Zara", "hn": "5"})
    check("added", (out.status_code, out.json()["warnings"]), (201, ["kept by desk"]))
    check("the first still answers", phone.say("hello"), before)


def test_same_person_only_for_staff_of_both(check, desk):
    _phone, _app, signed_in = desk
    _add(signed_in("sam", ["sample"]), "sample", ZARA)
    both, one = signed_in("both", ["sample", "other"]), signed_in("one", ["other"])
    check("offered, with the details both ask for", _on(_open(both), "other")["same_person"],
          [{"from": "Sample", "values": {"name": "Zara Testname", "hn": "MR-1"}}])  # fmt: skip
    check("not to staff of one", _on(_open(one), "other")["same_person"], [])


def test_correcting_and_a_new_code(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample", "other"])
    first = _add(c, "sample", ZARA).json()
    body = {"phone": PHONE, "programme": "sample"}
    path = f"{V2}/people/{first['id']}"
    check("corrected", c.patch(path, json={**body, "values": {**ZARA, "name": "Zara New"}}).status_code, 200)
    check("shown", _on(_open(c), "sample")["people"][0]["values"]["name"], "Zara New")
    again = c.post(path + "/code", json=body).json()
    phone.store.set_family_language(PHONE, "en")
    phone.say(first["code"])
    check("the earlier code stopped", _on(_open(c), "sample")["people"][0]["code_state"], "waiting")
    phone.say(again["code"])
    check("the new one works", _on(_open(c), "sample")["people"][0]["code_state"], "active")
    wrong = {**body, "programme": "other"}
    check("not through another chatbot", c.post(path + "/code", json=wrong).status_code, 400)


def test_staff_of_another_chatbot_can_do_nothing(check, desk):
    _phone, _app, signed_in = desk
    one = _add(signed_in("desk", ["sample"]), "sample", ZARA).json()["id"]
    c = signed_in("elsewhere", ["other"])
    body = {"phone": PHONE, "programme": "sample"}
    check("register", _add(c, "sample", {"name": "B"}, "923000007903").status_code, 403)
    check("correct", c.patch(f"{V2}/people/{one}", json={**body, "values": ZARA}).status_code, 403)
    check("a new code", c.post(f"{V2}/people/{one}/code", json=body).status_code, 403)


def test_a_possible_duplicate_is_asked_about(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["other"])
    out = _add(c, "other", {"name": "Twin", "hn": "1"})
    check("asked", (out.status_code, out.json()["needs_confirm"]), (409, True))
    check("nothing kept yet", phone.store.enrolment(PHONE), None)
    check("confirmed", _add(c, "other", {"name": "Twin", "hn": "1"}, confirm_duplicate=True).status_code, 201)


def test_a_chatbot_that_fails_stops_no_other(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample", "other"])
    _add(c, "other", {"name": "Zara", "hn": "5"})
    phone.bots["other"].crash = True
    page = _open(c)
    check("its section says so", (_on(page, "other")["failed"], _on(page, "sample")["failed"]), (True, False))
    check("the other saves", _more(c, "sample", ZARA).status_code, 201)


def test_nothing_to_fill_in_is_one_code_for_the_number(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["bare"])
    check("no fields", c.get(V2 + "/programmes").json()[0]["fields"], [])
    out = _add(c, "bare", {}).json()
    check("one only", _more(c, "bare", {}).status_code, 400)
    phone.store.set_family_language(PHONE, "en")
    phone.say(out["code"])
    check("its code works", phone.store.programme_unlocked(PHONE, "bare"), True)


def test_the_audit_log_keeps_ids_and_shows_names(check, desk):
    phone, app, signed_in = desk
    c = signed_in("desk", ["sample"])
    _add(c, "sample", ZARA)
    _open(c)
    kept = [dict(r) for r in phone.store.db.execute("SELECT * FROM audit")]
    check("no name, number or MR number kept", [w for w in ("Zara", PHONE, "MR-1") if w in str(kept)], [])
    rows = {r["action"]: r for r in audit_log.rows(phone.store, app.state.calls)}
    check("registered, by name and who did it",
          (rows["person_registered"]["child"], rows["person_registered"]["who"], rows["person_registered"]["detail"]),
          ("Zara Testname", "desk", "Sample, agreed at registration (study: no)"))  # fmt: skip
    check("looking is recorded, with who looked", rows["family_opened"]["who"], "desk")
    _open(c)
    looks = [r for r in audit_log.rows(phone.store, app.state.calls) if r["action"] == "family_opened"]
    check("once in half an hour: the page refreshes itself", len(looks), 1)


def test_who_may(check, desk):
    _phone, _app, signed_in = desk
    c = signed_in("dr", ["sample"], "doctor")
    check("only staff who use the registry", _open(c).get("error"), "You do not have permission to do this.")


def test_a_chatbot_keeps_its_own_people_wholly_or_not(check, desk):
    phone, _app, _signed_in = desk
    bot = phone.bots["other"]
    check("whole", plug.bot_problem(bot), None)
    del bot.edit_subject
    check("part", "edit_subject" in (plug.bot_problem(bot) or ""), True)


def test_a_number_typed_wrong_joins_no_one_elses_family(check, desk):
    _phone, _app, signed_in = desk
    c = signed_in("desk", ["other"])
    _add(c, "other", {"name": "Zara", "hn": "5"})
    out = _add(c, "other", {"name": "Someone", "hn": "6"})
    check("refused, and said why", (out.status_code, "already registered" in out.json()["error"]), (400, True))
    check("agreed once for each chatbot", _more(c, "other", {"name": "B", "hn": "7"}, agreed=False).status_code, 201)


def test_searching_shows_only_what_was_asked_for(check, desk):
    _phone, _app, signed_in = desk
    c = signed_in("desk", ["sample", "other"])
    second, third = "923000007902", "923000007903"
    _add(c, "sample", ZARA)
    _add(c, "other", {"name": "Bilal Testname", "hn": "5"}, second)
    _add(c, "sample", {"name": "زارا"}, third)
    check("by name, in either's records", (_find(c, "zara"), _find(c, "bilal")), ([PHONE], [second]))
    check("in Urdu", _find(c, "زارا"), [third])
    check("by MR number", _find(c, "mr-1"), [PHONE])
    check("by the number, as staff write it", (_find(c, "0300 0007902"), _find(c, "7903")), ([second], [third]))
    check("not by a date of birth", _find(c, "1980-02"), [])
    check("nothing like it", _find(c, "nobody"), [])
    for words in ("7", "za", "%", "___"):
        got = c.post(V2 + "/find", json={"words": words})
        check(f"never everyone: {words}", got.json().get("numbers", []), [])


def test_the_opening_list_is_what_needs_doing(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample"])
    code = _add(c, "sample", ZARA).json()["code"]
    phone.store.db.execute("UPDATE enrolment SET created_at='2026-01-05T08:00:00+00:00'")
    phone.store.db.commit()
    rows = c.post(V2 + "/find", json={}).json()["numbers"]
    check("a code waiting", [(r["names"], r["needs"]) for r in rows], [(["Zara Testname"], "waiting")])
    phone.store.set_family_language(PHONE, "en")
    phone.say(code)
    check("used, and not registered today: off the list", _find(c), [])
    check("still found", _find(c, "zara"), [PHONE])


def test_the_search_keeps_the_chatbots_apart(check, desk):
    _phone, _app, signed_in = desk
    _add(signed_in("desk", ["sample"]), "sample", ZARA)
    c = signed_in("elsewhere", ["other"])
    check("not by name, number or in the opening list", (_find(c, "zara"), _find(c, "7901"), _find(c)), ([], [], []))
    n = {"phone": PHONE}
    check("nor switched off by them", c.post(V2 + "/numbers/access", json={**n, "on": False}).status_code, 403)
    check("nor its language changed", c.post(V2 + "/numbers/language", json={**n, "language": "ur"}).status_code, 403)


def test_stopping_one_chatbot_and_turning_it_on_again(check, desk):
    phone, _app, signed_in = desk
    c = signed_in("desk", ["sample", "other"])
    one = _add(c, "sample", ZARA).json()
    body = {"phone": PHONE, "programme": "sample"}
    check("not the only one", c.post(V2 + "/numbers/stop", json=body).status_code, 400)
    _more(c, "other", {"name": "Zara", "hn": "5"})
    check("stopped", c.post(V2 + "/numbers/stop", json=body).status_code, 200)
    phone.store.set_family_language(PHONE, "en")
    phone.say(one["code"])
    check("its unused code no longer works", phone.store.programme_unlocked(PHONE, "sample"), False)
    section = _on(_open(c), "sample")
    phone.store.db.execute("UPDATE enrolment SET created_at='2026-01-05T08:00:00+00:00'")
    phone.store.db.execute("UPDATE access_code SET verified_at='2026-01-05T08:00:00+00:00' WHERE programme='other'")
    phone.store.db.commit()
    check("nor is it something to do", _find(c), [])
    check("its person is kept", (section["on"], len(section["people"])), (False, 1))
    again = c.post(f"{V2}/people/{one['id']}/code", json=body).json()["code"]
    check("on again with a new code", _on(_open(c), "sample")["on"], True)
    phone.say(again)
    check("which works", phone.store.programme_unlocked(PHONE, "sample"), True)
    check("and the other was never touched", phone.store.programmes(PHONE), {"sample", "other"})
