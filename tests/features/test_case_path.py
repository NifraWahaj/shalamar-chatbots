"""The Path tab of any chatbot's cases: everything it can ask and conclude, laid out from what it
declares (Description.path), and one case's own route over it (src/shalamar/chart.py).

    uv run pytest tests/features/test_case_path.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import OTHER, SAMPLE

from shalamar import accounts, chart, plug, programmes, web

PASSWORD = "a-long-test-password"
PATH = (
    plug.Area(
        "Pain",
        ("pain", "days"),
        {"bad": plug.Result("Bad pain", "emergency", "book", page=3, term="Dolor")},
        gated=True,
    ),
    plug.Area("Other", ("else",), {"fine": plug.Result("Nothing else", "home", where="Note 1")}),
)
DRAWN = replace(
    SAMPLE,
    sources=(plug.Source("book", "A book"),),
    questions={q: plug.Question(f"{q}?") for q in ("pain", "days", "else")},
    path=PATH,
)


def test_the_chart(check):
    assert plug.description_problem(DRAWN) is None
    drawn = chart.of(DRAWN)
    assert drawn is not None
    nodes = {n["id"]: n for n in drawn["nodes"]}
    check(
        "a column for each area",
        [nodes[n]["x"] for n in ("start", "q:pain", "q:else", "t:emergency")],
        [0, 300, 600, 940],
    )
    check("its questions in order, then its results", sorted(("q:pain", "q:days", "c:bad"), key=lambda n: nodes[n]["y"]),
          ["q:pain", "q:days", "c:bad"])  # fmt: skip
    check("no two boxes in one place", len({(n["x"], n["y"]) for n in drawn["nodes"]}), len(drawn["nodes"]))
    check("a result and where it is written", [nodes["c:bad"][k] for k in ("label", "colour", "clinical", "page")],
          ["Bad pain", "red", "Dolor", "A book, page 3"])  # fmt: skip
    check("only the outcomes it has, in its own words", {n["id"]: n["label"] for n in drawn["nodes"] if n["kind"] == "tier"},
          {"t:home": "Care at home", "t:emergency": "Go to emergency"})  # fmt: skip
    lines = {(e["source"], e["target"]): e["label"] for e in drawn["edges"]}
    check("a first question answered no goes on to the next area", (lines["q:pain", "q:days"], lines["q:pain", "q:else"]),
          ("yes", "no"))  # fmt: skip
    check("one that declares no path has none", chart.of(SAMPLE), None)


def test_a_question_asked_before_the_one_that_opens_an_area(check):
    """A reading taken first, whatever the answer to the question it comes before."""
    first = plug.Area("Pain", ("else", "pain", "days"), gated=True, gate_at=1)
    drawn = chart.of(replace(DRAWN, path=(first, plug.Area("Last", ("last",))),
                             questions={**DRAWN.questions, "last": plug.Question("last?")}))  # fmt: skip
    assert drawn is not None
    lines = {(e["source"], e["target"]): e["label"] for e in drawn["edges"]}
    check("it leads to that question", lines["q:else", "q:pain"], "")
    check("which alone is answered yes or no", (lines["q:pain", "q:days"], lines["q:pain", "q:last"]), ("yes", "no"))
    check("and is the one marked", [n["id"] for n in drawn["nodes"] if n.get("gate")], ["q:pain"])


def test_as_many_outcomes_as_it_has(check):
    """Two in one colour keep their own boxes, and the most urgent stands last."""
    many = tuple(plug.Outcome(i, i.title(), c) for i, c in (("now", "red"), ("soon", "yellow"), ("later", "yellow")))
    results = {f"r_{o.id}": plug.Result(o.label, o.id) for o in many}
    drawn = chart.of(replace(DRAWN, outcomes=many, path=(plug.Area("Pain", ("pain",), results),)))
    assert drawn is not None
    tiers = sorted((n for n in drawn["nodes"] if n["kind"] == "tier"), key=lambda n: n["y"])
    check("a box for each", [(n["id"], n["colour"]) for n in tiers],
          [("t:later", "yellow"), ("t:soon", "yellow"), ("t:now", "red")])  # fmt: skip
    lines = {(e["source"], e["target"]) for e in drawn["edges"]}
    check("each result leads to its own", lines >= {("c:r_soon", "t:soon"), ("c:r_later", "t:later")}, True)


def test_a_cases_own_route(check, phone, tmp_path, monkeypatch):
    monkeypatch.setattr(programmes, "described", lambda: (DRAWN, OTHER))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    boss = {"id": "x", "username": "boss", "name": "Boss"}

    def signed_in(username: str, works: list[str]) -> TestClient:
        accounts.create(phone.store, boss, username, username, ["doctor"], PASSWORD, job_title="medical_officer",
                        works_in=works)  # fmt: skip
        c = TestClient(app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    phone.ready({"sample", "other"})
    bot = phone.bots["sample"]
    bot.seen[PHONE] = ["chest pain"]
    plain = bot.case
    bot.case = lambda ref: {
        **plain(ref),
        "answered": [{"question": "pain", "answer": "Yes", "concern": True}, {"question": "gone", "answer": "x"},
                  {"question": "days", "answer": "Not sure", "unsure": True}],
        "found": ["bad", "unknown"],
    }  # fmt: skip
    mine = signed_in("dr.sample", ["sample"])
    mine.get("/api/v2/cases")
    got = mine.get("/api/v2/cases/S-0001").json()
    check("each answer, in order; one not on the chart left out",
          [(s["sign"], s["answer"], s["present"], s["unsure"]) for s in got["route"]["steps"]],
          [("pain", "Yes", True, False), ("days", "Not sure", None, True)])  # fmt: skip
    check("what it reached", [(f["name"], f["outcome"]) for f in got["route"]["findings"]], [("bad", "emergency")])
    check("and where each question comes from", sorted(got["questions"]), ["days", "pain"])
    address = "/api/v2/programmes/sample/chart"
    check("its chart", len(mine.get(address).json()["nodes"]), 10)
    check("not for another programme's staff", signed_in("dr.other", ["other"]).get(address).status_code, 404)
    check("none for a chatbot with no path", signed_in("dr.both", ["sample", "other"])
          .get("/api/v2/programmes/other/chart").status_code, 404)  # fmt: skip


def test_a_case_that_is_its_list_row_and_more(check, phone, tmp_path, monkeypatch):
    """`steps` is how many, in the list and on the page alike: a chatbot may give its row again in
    `case`. A case in a wrong shape does not open; the server carries on."""
    described = replace(DRAWN, steps_word=("answer", "answers"))
    monkeypatch.setattr(programmes, "described", lambda: (described, OTHER))
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=tmp_path / "dist")
    accounts.create(phone.store, {"id": "x", "username": "boss", "name": "Boss"}, "dr", "Dr", ["doctor"], PASSWORD,
                    job_title="medical_officer", works_in=["sample"])  # fmt: skip
    c = TestClient(app)
    c.post("/api/v2/auth/login", json={"username": "dr", "password": PASSWORD})
    phone.ready({"sample", "other"})
    bot = phone.bots["sample"]
    bot.seen[PHONE] = ["chest pain"]
    rows, plain = bot.cases, bot.case
    bot.cases = lambda: [{**r, "steps": 2} for r in rows()]
    check("in the list", [r["progress"] for r in c.get("/api/v2/cases").json()], ["2 answers"])

    def page(**more):
        bot.case = lambda ref: {**plain(ref), "steps": 2, **more}
        got = c.get("/api/v2/cases/S-0001")
        return got.status_code, [s["sign"] for s in got.json()["route"]["steps"]] if got.is_success else None

    check("its page, with no route given", page(), (200, []))
    check("with its route", page(answered=[{"question": "pain", "answer": "Yes"}]), (200, ["pain"]))
    check("a number for the route", page(answered=2), (503, None))
    check("the route under the number's name", page(steps=[{"question": "pain", "answer": "Yes"}]), (503, None))
    check("any other part in a wrong shape", page(sections=7), (503, None))
    check("the list still opens", c.get("/api/v2/cases").status_code, 200)


@pytest.mark.parametrize(
    ("path", "said"),
    [
        ((plug.Area("", ("pain",)),), "with a title"),
        ((plug.Area("A", ()),), "at least one question"),
        ((plug.Area("A", ("gone",)),), "not one of its questions"),
        ((plug.Area("A", ("pain",), gated=True, gate_at=1),), "not the place of one"),
        ((plug.Area("A", ("pain",)), plug.Area("B", ("pain",))), "there twice"),
        ((plug.Area("A", ("pain",), {"r": plug.Result("R", "pink")}),), "not one of its outcomes"),
        ((plug.Area("A", ("pain",), {"r": plug.Result("R", "home", source="x")}),), "not one of its sources"),
    ],
)
def test_a_wrong_path_is_refused_when_loaded(path, said):
    assert said in (plug.description_problem(replace(DRAWN, path=path)) or "")
