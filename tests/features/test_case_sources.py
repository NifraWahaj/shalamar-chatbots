"""What staff see of a case is what the family saw, and where it comes from: a question's picture,
buttons and rule, the reasons for a result with the page they are written on, and the rules version
it was answered with. Any chatbot's, from what it declares (src/shalamar/sources.py, chatlog.py).

    uv run pytest tests/features/test_case_sources.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import OTHER, SAMPLE

from shalamar import accounts, media, plug, programmes, web
from shalamar.items import Item

PASSWORD = "a-long-test-password"
DAYS = plug.Question(
    "How many days?",
    records="how long it has lasted",
    rules=(
        plug.Rule("Seen today", outcome="emergency", source="protocol", page=4),
        plug.Rule("Our own rule", where="Note 2"),
    ),
)


@pytest.fixture
def portal(phone, tmp_path, monkeypatch):
    """Two stand-ins, the first with a source, a question and a picture both of them have a file for."""
    for name in ("sample", "other"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "look.jpg").write_bytes(name.encode())
    (tmp_path / "protocol.pdf").write_bytes(b"%PDF-1.4")
    sample = replace(
        SAMPLE,
        media=tmp_path / "sample",
        sources=(plug.Source("protocol", "Clinic protocol", tmp_path / "protocol.pdf"), plug.Source("book", "A book")),
        questions={"days": DAYS, "never": DAYS},
    )
    assert plug.description_problem(sample) is None
    both = (sample, replace(OTHER, media=tmp_path / "other"))
    monkeypatch.setattr(programmes, "described", lambda: both)
    monkeypatch.setattr(programmes, "declared", lambda: both)
    bot = phone.bots["sample"]
    bot.case_of = lambda patient: "c-7901"
    bot.handle = lambda patient, text=None, *, message_id=None: [
        Item("image", "Does it look like this?", file=tmp_path / "sample" / "look.jpg"),
        Item("choice", "How many days?", options=[{"id": "d1", "label": "One day"}], question="days"),
    ]
    phone.ready({"sample", "other"})
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    for username, works in (("dr.sample", ["sample"]), ("dr.other", ["other"])):
        accounts.create(phone.store, boss, username, username, ["doctor"], PASSWORD, job_title="medical_officer",
                        works_in=works)  # fmt: skip

    def signed_in(username: str) -> TestClient:
        c = TestClient(app, follow_redirects=False)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    phone.say("hi")
    phone.say("1")
    bot.seen[PHONE] = ["asked"]
    phone.say("it hurts")
    phone.say("One day", tap="d1")
    return bot, signed_in, app


def _case(client: TestClient) -> dict:
    client.get("/api/v2/cases")
    got = client.get("/api/v2/cases/S-0001")
    assert got.status_code == 200, got.text
    return got.json()


def test_the_conversation_as_the_family_had_it(check, portal):
    _bot, signed_in, _app = portal
    chat = _case(signed_in("dr.sample"))["conversation"]
    at = next(i for i, m in enumerate(chat) if m["text"] == "it hurts")
    picture, asked, tapped = chat[at + 1 : at + 4]
    check("the picture, with its words", (picture["text"], picture["data"]["image"]),
          ("Does it look like this?", "sample/look.jpg"))  # fmt: skip
    check("the buttons", [o["label"] for o in asked["data"]["options"]], ["One day"])
    check("which question it was", asked["question"], "days")
    check("a tap, in the button's words", (tapped["direction"], tapped["text"]), ("in", "One day"))
    check("its own picture, not the other chatbot's of the same name", media.find("sample/look.jpg").read_bytes(),
          b"sample")  # fmt: skip


def test_where_a_question_comes_from(check, portal):
    _bot, signed_in, _app = portal
    asked = _case(signed_in("dr.sample"))["questions"]
    check("only the questions it was asked", list(asked), ["days"])
    first, second = asked["days"]["rules"]
    check("its rule, outcome and page", (first["name"], first["outcome"], first["source"], first["link"]),
          ("Seen today", {"id": "emergency", "label": "Go to emergency", "colour": "red"}, "Clinic protocol", "/sources/sample/protocol#page=4"))  # fmt: skip
    check("a rule with no document says where in words", (second["source"], second["link"]), ("Note 2", None))
    check("the pages to open", asked["days"]["documents"],
          [{"name": "Clinic protocol", "pages": [{"page": 4, "link": "/sources/sample/protocol#page=4"}]}])  # fmt: skip


def test_the_reasons_and_the_rules_version(check, portal):
    bot, signed_in, _app = portal
    plain = bot.case
    bot.case = lambda ref: {
        **plain(ref),
        "rules_version": "2026.1",
        "reasons": [
            {
                "title": "Three days",
                "text": "Longer than two.",
                "outcome": "emergency",
                "source": "protocol",
                "page": 4,
            },
            {"title": "By the book", "text": "", "source": "book", "page": 9},
        ],
    }
    got = _case(signed_in("dr.sample"))
    check("the version it was answered with", got["rules_version"], "2026.1")
    check("why, and the page", got["reasons"][0], {
        "title": "Three days", "text": "Longer than two.", "colour": "red", "source": "Clinic protocol", "page": 4,
        "link": "/sources/sample/protocol#page=4"})  # fmt: skip
    check(
        "a source with no file has no link", (got["reasons"][1]["source"], got["reasons"][1]["link"]), ("A book", None)
    )
    bot.case = plain
    got = _case(signed_in("dr.sample"))
    check("a chatbot that gives neither", (got["rules_version"], got["reasons"]), ("", []))


def test_who_may_open_a_source(check, portal):
    _bot, signed_in, app = portal
    address = "/sources/sample/protocol"
    got = signed_in("dr.sample").get(address)
    check("its own staff", (got.status_code, got.headers["content-type"]), (200, "application/pdf"))
    check("another programme's staff", signed_in("dr.other").get(address).status_code, 404)
    check("nobody signed in", TestClient(app, follow_redirects=False).get(address).status_code, 302)
    mine = signed_in("dr.sample")
    check("only what is declared", [mine.get(f"/sources/{x}").status_code for x in ("sample/book", "sample/x", "no/protocol")],
          [404, 404, 404])  # fmt: skip


@pytest.mark.parametrize(
    ("wrong", "said"),
    [
        ({"sources": (plug.Source("Bad Id", "x"),)}, "must be a plug.Source"),
        ({"sources": (plug.Source("a", "x"), plug.Source("a", "y"))}, "there twice"),
        ({"sources": (plug.Source("a", " "),)}, "no name"),
        ({"questions": {"q": plug.Question("")}}, "with its text"),
        ({"questions": {"q": plug.Question("Q?", rules=(plug.Rule("r", source="gone"),))}}, "not one of its sources"),
        (
            {"questions": {"q": plug.Question("Q?", rules=(plug.Rule("r", outcome="pink"),))}},
            "is not one of its outcomes",
        ),
    ],
)
def test_a_wrong_declaration_is_refused_when_loaded(wrong, said):
    assert said in (plug.description_problem(replace(SAMPLE, **wrong)) or "")
