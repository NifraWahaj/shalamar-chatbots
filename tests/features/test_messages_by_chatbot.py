"""Each message in the conversation log belongs to the chatbot it was for: what a family tells one
chatbot is never shown to another's staff. Played through the platform alone, with two stand-in
chatbots that say which case a family is on (`case_of`).

    uv run pytest tests/features/test_messages_by_chatbot.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import SAMPLE

from shalamar import accounts, web


@pytest.fixture
def two(phone):
    """A family signed up for both stand-ins. `cases` holds the case each has open, if any."""
    cases: dict[str, str] = {}
    for programme, bot in phone.bots.items():
        bot.case_of = lambda patient, p=programme: cases.get(p)
    phone.ready({"sample", "other"})
    return phone, cases


def _texts(store, ref: str) -> list[str]:
    return [m["text"] for m in store.messages(ref)]


def test_one_chatbots_words_never_join_anothers_case(check, two):
    phone, cases = two
    phone.say("hi")
    phone.say("1")
    phone.say("words for sample")  # Sample has no case open yet
    phone.say("menu")
    phone.say("2")
    cases["other"] = "o-1"
    phone.say("words for other")
    kept = _texts(phone.store, "o-1")
    check("its own words are in its case", "words for other" in kept, True)
    check("the other chatbot's are not", "words for sample" in kept, False)
    phone.say("menu")
    phone.say("1")
    cases["sample"] = "s-1"
    phone.say("more for sample")
    kept = _texts(phone.store, "s-1")
    check("they join their own case once it opens", ("words for sample" in kept, "more for sample" in kept),
          (True, True))  # fmt: skip
    check("which has none of the other's", "words for other" in kept, False)


@pytest.fixture
def staff(two, tmp_path):
    """The staff pages on the two stand-ins, signed in as a doctor who works in both."""
    phone, _cases = two
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    password = "a-long-test-password"
    accounts.create(phone.store, boss, "dr.both", "Dr Both", ["doctor"], password, job_title="medical_officer",
                    works_in=["sample", "other"])  # fmt: skip
    client = TestClient(app)
    assert client.post("/api/v2/auth/login", json={"username": "dr.both", "password": password}).status_code == 200
    return client


def test_two_chatbots_with_the_same_case_id(check, two, staff):
    """A stand-in's own id for a case is the number's last four digits, so these two families have
    the same id, one with each chatbot."""
    phone, cases = two
    neighbour = "923111117901"
    phone.ready({"other"}, neighbour)
    cases.update(sample="c-7901", other="c-7901")
    for number, pick in ((PHONE, "1"), (neighbour, "2")):
        phone.say("hi", phone=number)
        phone.say(pick, phone=number)
        phone.say(f"words of {number}", phone=number)
    rows = {r["programme"]: r for r in staff.get("/api/v2/cases").json()}
    homes = {p: phone.store.family_of("whatsapp", n) for p, n in (("sample", PHONE), ("other", neighbour))}
    check("each case is its own family's", {p: r["family"] for p, r in rows.items()}, homes)
    kept = {p: [m["text"] for m in phone.store.messages("c-7901", p)] for p in ("sample", "other")}
    check("and has only its own words", [f"words of {neighbour}" in kept["sample"], f"words of {PHONE}" in kept["other"]],
          [False, False])  # fmt: skip
    staff.post("/api/v2/cases/O-0001/stop", json={})
    phone.say("still here", phone=neighbour)
    rows = {r["programme"]: r for r in staff.get("/api/v2/cases").json()}
    check("only the stopped family's case is stopped", [bool(rows[p]["stopped_at"]) for p in ("sample", "other")],
          [False, True])  # fmt: skip


def test_the_case_page_shows_what_the_platform_kept(check, two, staff):
    """While staff have the family the chatbot hears nothing: what the family writes then, and what
    staff send, is on its case page too, in order."""
    phone, cases = two
    phone.say("hi")
    phone.say("1")
    cases["sample"] = "c-7901"
    phone.say("chest pain")
    staff.post("/api/v2/cases/S-0001/stop", json={"message": "call"})
    phone.say("please help")
    staff.post("/api/v2/cases/S-0001/resume", json={})
    staff.post("/api/v2/cases/S-0001/doctor-chat", json={"text": "How is Zara now?"})
    phone.say("a little better")
    who = {"in": "family", "staff": "staff", "doctor": "staff"}
    chat = staff.get("/api/v2/cases/S-0001").json()["conversation"]
    said = [(who.get(m["direction"]) or who.get(m["kind"], "chatbot"), m["text"]) for m in chat]
    check("the conversation", said[said.index(("family", "chest pain")) :], [
        ("family", "chest pain"), ("chatbot", "Sample heard: chest pain"),
        ("chatbot", SAMPLE.stopped_line), ("staff", "Shalamar staff will call you."),
        ("family", "please help"), ("chatbot", SAMPLE.stopped_line),
        ("chatbot", SAMPLE.resumed_line), ("staff", "Shalamar Hospital: How is Zara now?"),
        ("family", "a little better"), ("chatbot", "Sent to Shalamar staff, who will reply here."),
    ])  # fmt: skip
    row = staff.get("/api/v2/cases").json()[0]
    check("nothing of it in the case list", "please help" in str(row), False)


def test_a_chatbot_that_names_no_case_shows_its_own_conversation(check, two, staff):
    phone, _cases = two
    del phone.bots["sample"].case_of
    phone.say("hi")
    phone.say("1")
    phone.say("chest pain")
    said = [m["text"] for m in staff.get("/api/v2/cases/S-0001").json()["conversation"]]
    check("as it gives it", said, ["(opened)", "chest pain"])
