"""The results a chatbot declares, as many as it has (plug.Outcome): in the case list, the staff pages'
filter and the case page; and what happens to one it did not declare.

    uv run pytest tests/features/test_outcomes.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import OTHER, SAMPLE

from shalamar import accounts, plug, programmes, web
from shalamar.plug import Outcome

PASSWORD = "a-long-test-password"
MANY = (
    Outcome("emergency", "Go to emergency", "red"),
    Outcome("urgent", "See a doctor within 48 hours", "orange"),
    Outcome("this_week", "See a doctor this week", "yellow"),
    Outcome("soon", "Book a visit soon", "yellow"),
    Outcome("home", "Care at home", "green"),
    Outcome("noted", "Question answered", "blue"),
)


@pytest.mark.parametrize(
    ("outcomes", "why"),
    [
        (MANY, None),
        ((), None),
        ((Outcome("a", "A", "purple"),), "colour"),
        ((Outcome("Too bad", "A", "red"),), "lower-case"),
        ((Outcome("a", " ", "red"),), "label"),
        ((Outcome("a", "A", "green"), Outcome("a", "B", "green")), "twice"),
        ((Outcome("a", "A", "green"), Outcome("b", "A", "green")), "twice"),
        ((Outcome("a", "A", "green"), Outcome("b", "B", "red")), "most urgent goes first"),
        (("red",), "plug.Outcome"),
    ],
)
def test_what_may_be_declared(outcomes, why):
    problem = plug.description_problem(replace(SAMPLE, outcomes=outcomes))
    assert problem is None if why is None else why in str(problem)


def test_a_rule_names_one_of_its_outcomes():
    wrong = replace(SAMPLE, questions={"q": plug.Question("Q?", rules=(plug.Rule("R", outcome="red"),))})
    assert "is not one of its outcomes" in str(plug.description_problem(wrong))


def test_every_result_keeps_its_own_name(check, phone, tmp_path, monkeypatch):
    described = (replace(SAMPLE, outcomes=MANY), OTHER)
    monkeypatch.setattr(programmes, "described", lambda: described)
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(phone.store, boss, "dr", "Dr", ["doctor"], PASSWORD, job_title="medical_officer",
                    works_in=["sample"])  # fmt: skip
    mine = TestClient(app)
    assert mine.post("/api/v2/auth/login", json={"username": "dr", "password": PASSWORD}).status_code == 200
    phone.ready({"sample", "other"})
    bot = phone.bots["sample"]
    bot.seen[PHONE], bot.done = ["hello"], {PHONE}
    plain = bot._row

    def shown(**given) -> tuple[dict, int, dict]:
        bot._row = lambda patient: {**plain(patient), **given}
        row = mine.get("/api/v2/cases").json()[0]
        page = mine.get("/api/v2/cases/S-0001")
        return row, page.status_code, page.json()

    for o in MANY:
        row, _, page = shown(outcome=o.id)
        want = {"id": o.id, "label": o.label, "colour": o.colour}
        check(f"{o.label}: in the list and on its page", (row["outcome"], page["outcome"]), (want, want))
    row, _, _ = shown(outcome="this_week", differs_today="urgent")
    check("what today's rules would give, by name", row["differs_today"]["label"], "See a doctor within 48 hours")

    row, status, _ = shown(outcome="Tier 9")
    check("one it did not declare is never shown as no result: withheld, and staff told",
          (row["outcome"], row["attention"], status),
          (None, "Details withheld: chatbot sent them in the wrong shape", 404))  # fmt: skip
    check("the pages are told every result, in order, for the filter",
          [[o["label"] for o in p["outcomes"]] for p in mine.get("/api/v2/programmes").json()],
          [[o.label for o in MANY], ["Go to emergency", "Care at home"]])  # fmt: skip
