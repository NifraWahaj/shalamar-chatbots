"""The children, through the declaration any chatbot makes for the shared Patient Registry
(`Description.registers` and its hooks): the same checks and records as its own screens.

    uv run pytest tests/features/test_children_declared.py
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from shalamar import clock, plug, programmes
from shalamar.store import PlatformStore
from shalamar_paediatrics import bot
from shalamar_paediatrics.staff import registration

BY = {"username": "desk", "name": "Desk"}
PHONE, OTHER = "923000006101", "923000006102"
BORN = (clock.today() - timedelta(days=700)).isoformat()
AISHA = {"name": "Aisha Testname", "dob": BORN, "mr": "MR-61"}


@pytest.fixture
def made(tmp_path):
    return bot.make(tmp_path, platform=PlatformStore(tmp_path / "t.db"))


def test_its_declaration_loads(check):
    check("no problem", plug.description_problem(bot.DESCRIPTION), None)
    check("the three details staff fill in", [f.id for f in bot.DESCRIPTION.registers.fields], ["name", "dob", "mr"])


def test_a_child_through_the_declaration(check, made):
    check("nobody yet, and no family made by looking", made.subjects(PHONE), [])
    check("no household", made.conv.store.db.execute("SELECT COUNT(*) FROM household").fetchone()[0], 0)
    out = made.register_subject(PHONE, AISHA, BY, False)
    check("recorded, with no code", (set(out), out["warnings"]), ({"id", "warnings"}, []))
    found = (made.find_subjects("isha t"), made.find_subjects("mr-61"), made.find_subjects("nobody"))
    check("not found before the number is registered", found, ([], [], []))
    made.conv.store.link_phone(PHONE, made.conv.store.household_for("phone", PHONE), "Mother")
    found = (made.find_subjects("isha t"), made.find_subjects("mr-61"), made.find_subjects("nobody"))
    check("then by part of a name or MR number", found, ([PHONE], [PHONE], []))
    check("listed", made.subjects(PHONE), [{"id": out["id"], "values": AISHA}])
    check("named", made.subject_label(out["id"]), "Aisha Testname")


def test_the_same_checks_as_its_own_screens(check, made):
    store = made.conv.store
    first = made.register_subject(PHONE, AISHA, BY, False)["id"]
    programmes.add_programmes(store, PHONE, {"paediatrics"})
    store.link_phone(PHONE, store.household_for("phone", PHONE), "Mother")
    check("an MR number in use", "already registered" in made.register_subject(OTHER, AISHA, BY, False)["error"], True)
    twin = {**AISHA, "name": "Ayesha Testname", "mr": ""}
    asked = made.register_subject(OTHER, twin, BY, False)
    check("a possible duplicate is asked about", asked.get("needs_confirm"), True)
    check("and nothing kept until confirmed", made.subjects(OTHER), [])
    check("confirmed", "id" in made.register_subject(OTHER, twin, BY, True), True)
    check(
        "a date of birth is needed",
        "date of birth" in made.register_subject(OTHER, {"name": "Z"}, BY, False)["error"],
        True,
    )
    check("corrected", made.edit_subject(first, {**AISHA, "name": "Aisha Corrected"}, BY, True), {"ok": True})
    check("and shown so", made.subjects(PHONE)[0]["values"]["name"], "Aisha Corrected")
    check("a child of no one", "error" in made.edit_subject("nobody", AISHA, BY, False), True)


def test_a_child_outside_the_ages_is_not_registered(check, made):
    old = (clock.today() - timedelta(days=365 * 8)).isoformat()
    out = made.register_subject(PHONE, {"name": "Omar Testname", "dob": old}, BY, False)
    check("refused", "outside 2 to 59 months" in out.get("error", ""), True)
    check("and nothing kept", made.subjects(PHONE), [])
    young = (clock.today() - timedelta(days=20)).isoformat()
    check(
        "too young too",
        "error" in made.register_subject(PHONE, {"name": "Baby Testname", "dob": young}, BY, False),
        True,
    )
    check(
        "even when a duplicate is confirmed",
        "error" in made.register_subject(PHONE, {"name": "Omar Testname", "dob": old}, BY, True),
        True,
    )


def test_a_child_from_the_shared_registry(check, tmp_path):
    """The whole way: the shared endpoint, the child in its own records, the code on WhatsApp."""
    from fastapi.testclient import TestClient

    from shalamar import accounts, web

    store = PlatformStore(tmp_path / "w.db")
    made = bot.make(tmp_path, platform=store)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    app = web.create_app(store, chatbots=[plug.Loaded("children", bot.DESCRIPTION, made)], frontend_dist=dist)
    pw = "a-long-test-password"
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(store, boss, "desk", "Desk", ["registration_officer"], pw, works_in=["paediatrics"])
    c = TestClient(app)
    c.post("/api/v2/auth/login", json={"username": "desk", "password": pw})
    body = {"phone": PHONE, "programme": "paediatrics", "values": AISHA, "agreed": True, "relation": "Mother"}
    out = c.post("/api/v2/registry/people", json=body)
    check("registered", (out.status_code, len(out.json()["code"])), (201, 6))
    check(
        "in its own list too",
        [c["name"] for c in registration.family(made.conv.store, PHONE)["children"]],
        ["Aisha Testname"],
    )
    check("the same child's code", store.code("paediatrics", made.subjects(PHONE)[0]["id"])["phone"], PHONE)
    twin = {**body, "phone": OTHER, "values": {**AISHA, "name": "Ayesha Testname", "mr": ""}}
    asked = c.post("/api/v2/registry/people", json=twin)
    check(
        "a possible duplicate, asked as on its own screens",
        (asked.status_code, asked.json()["needs_confirm"]),
        (409, True),
    )
