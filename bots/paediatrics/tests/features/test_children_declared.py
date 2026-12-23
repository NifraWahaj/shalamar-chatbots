"""The children, through the declaration any chatbot makes for the shared Patient Registry
(`Description.registers` and its hooks): the same checks and records as its own screens.

    uv run pytest tests/features/test_children_declared.py
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from shalamar import clock, plug, programmes
from shalamar.store import PlatformStore
from shalamar_paediatrics import bot, registration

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


def test_a_child_outside_the_ages_is_said(check, made):
    old = (clock.today() - timedelta(days=365 * 8)).isoformat()
    out = made.register_subject(PHONE, {"name": "Omar Testname", "dob": old}, BY, False)
    check("as on its own screens", "outside 2 to 59 months" in out["warnings"][0], True)
    check("the same words", out["warnings"], registration._outside("Omar Testname", 96))
