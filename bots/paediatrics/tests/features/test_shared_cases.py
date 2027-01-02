"""Every programme's cases on the staff pages (src/shalamar/cases.py): a plugged-in chatbot
lists its cases, shows one and raises alerts through hooks in one shared shape; the case list, the
case page and the shared actions (stop, message, resume, doctor chat, take, review) serve it as they
serve paediatrics; cases are named by their case number; the Audit Log names them by number and
programme only.

    uv run pytest tests/features/test_shared_cases.py

No other chatbot is plugged in today, so a stand-in ("sample", from test_router) is used.
"""

import time
from dataclasses import replace
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient
from helpers import born, paediatric_calls, registered_for
from test_router import PHONE, SAMPLE, SAMPLE_DESCRIPTION, FakeBot, Phone

from shalamar import accounts, audit_log, cases, plug, programmes, staff_actions
from shalamar_paediatrics import description as paediatric_description
from shalamar_paediatrics.staff import registration

V2 = "/api/v2"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}
DESCRIBED = replace(
    SAMPLE_DESCRIPTION,
    outcomes=(plug.Outcome("emergency", "Go to emergency", "red"), plug.Outcome("home", "Fine at home", "green")),
    stopped_line="The sample chatbot is not available to you just now. In an emergency, call 1122.",
    resumed_line="The sample chatbot is available to you again.",
    staff_messages=({"id": "call", "label": "We will call", "text": "Shalamar staff will call you."},),
)


class WithCases(FakeBot):
    """The stand-in chatbot, with one case on the registered family's number."""

    def __init__(self, slow: float = 0) -> None:
        super().__init__()
        self.slow = slow
        self.raise_alert = False

    def _row(self):
        return {
            "ref": "c1",
            "patient": "Zara Testname",
            "phone": PHONE,
            "started_at": "2026-12-22T09:00:00+00:00",
            "last_at": "2026-12-22T09:05:00+00:00",
            "state": "finished",
            "outcome": "emergency",
        }

    rows_extra: ClassVar[dict] = {}

    def cases(self):
        if self.slow:
            time.sleep(self.slow)
        return [{**self._row(), **self.rows_extra}]

    def case(self, ref):
        if ref != "c1":
            return None
        return {
            **self._row(),
            "sections": [{"heading": "Why", "lines": ["Chest pain for two hours."]}],
            "conversation": [
                {"who": "family", "text": "chest pain", "at": "2026-12-22T09:00:00+00:00"},
                {"who": "chatbot", "text": "Go to emergency now.", "at": "2026-12-22T09:01:00+00:00"},
            ],
        }

    def alerts(self, patient):
        if not self.raise_alert:
            return []
        return [{"ref": "c1", "level": "bad", "title": "Red outcome: phone the family", "detail": ""}]


@pytest.fixture
def sample(monkeypatch):
    """The stand-in programme on the staff pages, beside paediatrics."""
    both = (paediatric_description.DESCRIPTION, DESCRIBED)
    monkeypatch.setattr(programmes, "described", lambda: both)
    return both


@pytest.fixture
def portal(staff_app, staff_conv, sample):
    bot = WithCases()
    staff_app.state.calls = plug.Calls(
        [*staff_app.state.calls.bots.values(), plug.Loaded("sample_bot", DESCRIBED, bot)]
    )
    store = staff_conv.store
    registration.register(
        store, {"id": "x", "username": "nurse", "name": "Nurse"}, PHONE, "", [{"name": "Zara", "dob": born(36)}]
    )
    registered_for(store, PHONE, {"paediatrics", SAMPLE})
    for username, works in (("dr.both", ["paediatrics", SAMPLE]), ("dr.peds", ["paediatrics"])):
        accounts.create(store, BOSS, username, username, ["doctor"], PW, job_title="medical_officer", works_in=works)

    def signed_in(username):
        c = TestClient(staff_app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PW}).status_code == 200
        # A case gets its number when it is first listed (or alerted): links come from there.
        c.get(V2 + "/cases")
        return c

    return store, bot, signed_in


def test_the_list_shows_only_what_the_platform_makes(check, portal):
    _store, bot, signed_in = portal
    rows = [r for r in signed_in("dr.both").get(V2 + "/cases").json() if r["programme"] == SAMPLE]
    check("its case, by its own prefix", [r["id"] for r in rows], ["S-0001"])
    row = rows[0]
    check(
        "initials, last four digits and the outcome its chatbot declared",
        (row["patient"], row["who"], row["outcome"]),
        ("Z.T.", "•••" + PHONE[-4:], {"id": "emergency", "label": "Go to emergency", "colour": "red"}),
    )
    shown = " ".join(str(v) for v in row.values())
    check("no words of the chatbot's in the list", ("chest pain" in shown, "Zara" in shown), (False, False))
    # A case with words of its own for the list still lists, with its details withheld.
    bot.rows_extra = {"summary": "Zara Testname has chest pain"}
    (listed,) = [r for r in signed_in("dr.both").get(V2 + "/cases").json() if r["programme"] == SAMPLE]
    check("still listed, by case number", listed["case_number"], "S-0001")
    check("its details withheld", (listed["patient"], listed["attention"]), ("?", cases.WITHHELD))
    check("none of its words", "Zara" in " ".join(str(v) for v in listed.values()), False)
    bot.rows_extra = {}
    peds = signed_in("dr.peds").get(V2 + "/cases").json()
    check("staff of paediatrics only do not see it", [r for r in peds if r["programme"] == SAMPLE], [])


def test_its_case_page(check, portal):
    store, _bot, signed_in = portal
    c = signed_in("dr.both")
    got = c.get(V2 + "/cases/S-0001")
    check("opens, in the shared shape", (got.status_code, got.json()["sections"][0]["heading"]), (200, "Why"))
    check("its conversation", [m["direction"] for m in got.json()["conversation"]], ["in", "out"])
    check(
        "its own agreed messages",
        [m["id"] for m in c.get(V2 + "/staff-messages", params={"programme": SAMPLE}).json()],
        ["call"],
    )
    check("another programme's staff get 404", signed_in("dr.peds").get(V2 + "/cases/S-0001").status_code, 404)
    check("the paediatric tools are not its", c.get(V2 + "/cases/S-0001/medicine").status_code, 404)
    rows = audit_log.rows(store, c.app.state.calls)
    check("opening it is in the Audit Log by number and programme", [r["detail"] for r in rows if r["action"] == "case_viewed"][:1],
          ["Opened case S-0001 (Sample)"])  # fmt: skip
    stored = [r["detail"] for r in store.db.execute("SELECT detail FROM audit WHERE action='case_viewed'")]
    check("stored as the number and programme only", stored[:1], ["S-0001 sample"])


def test_the_shared_actions(check, portal):
    store, _bot, signed_in = portal
    c = signed_in("dr.both")
    check("stop", c.post(V2 + "/cases/S-0001/stop", json={"message": "call"}).status_code, 200)
    told = [q["text"] for q in store.take_outbox("whatsapp")]
    check("the family is told in its chatbot's words, and the message sent", told,
          [DESCRIBED.stopped_line, "Shalamar staff will call you."])  # fmt: skip
    check("resume", c.post(V2 + "/cases/S-0001/resume", json={}).status_code, 200)
    check("told again", [q["text"] for q in store.take_outbox("whatsapp")], [DESCRIBED.resumed_line])
    check("take", c.post(V2 + "/cases/S-0001/assignment/take", json={}).status_code, 200)
    check("review", c.post(V2 + "/cases/S-0001/assignment/review", json={"note": "seen"}).status_code, 200)
    words = [
        r["detail"] for r in audit_log.rows(store, c.app.state.calls) if r["action"] in ("case_taken", "case_reviewed")
    ]
    check("in the Audit Log by number and programme", sorted(words),
          ["Marked case S-0001 reviewed (Sample): seen", "Took case S-0001 (Sample)"])  # fmt: skip


def test_one_admin_with_every_role_works_in_both(check, portal, staff_conv, staff_app):
    """Someone who works in every programme sees one portal: both chatbots' cases in one list, each
    opening its own page, and one chatbot failing leaves the other's, and the rest, as they were."""
    store, bot, _signed_in = portal
    child = "923000000101"  # one of the test families
    staff_conv.greeting("web", child)
    for said in ("1", "he has a cough"):
        staff_conv.handle("web", child, said)
    roles = ["doctor", "viewer", "registration_officer", "programme_lead", "system_admin"]
    made = accounts.create(
        store, BOSS, "all", "All", roles, PW, job_title="consultant", works_in=["paediatrics", SAMPLE]
    )
    assert made.get("ok"), made
    c = TestClient(staff_app)
    assert c.post(V2 + "/auth/login", json={"username": "all", "password": PW}).status_code == 200

    def by_programme() -> dict:
        return {r["programme"]: r["id"] for r in c.get(V2 + "/cases").json()}

    mine = by_programme()
    check("one list, both chatbots", sorted(mine), ["paediatrics", SAMPLE])
    pages = {p: c.get(V2 + f"/cases/{number}").json() for p, number in mine.items()}
    check("each in the shape every case has", set(pages["paediatrics"]), set(pages[SAMPLE]))
    check("and its own", {p: page["programme"] for p, page in pages.items()}, {p: p for p in mine})

    def broken(*_args):
        raise RuntimeError("broken")

    bot.case = broken
    check("one that fails says so", c.get(V2 + f"/cases/{mine[SAMPLE]}").status_code, 503)
    check("the other's case opens", c.get(V2 + f"/cases/{mine['paediatrics']}").status_code, 200)
    check("both are still listed", by_programme(), mine)
    bot.cases = broken
    check("its list failing hides only its own", list(by_programme()), ["paediatrics"])
    rest = (
        "/staff",
        "/access",
        "/audit",
        "/announcements",
        "/alerts",
        "/parts",
        "/system/status",
        "/registry/programmes",
    )
    codes = {p: c.get(V2 + p).status_code for p in rest}
    check("the rest of the portal answers", {p: s for p, s in codes.items() if s != 200}, {})


def test_a_slow_chatbot_does_not_hold_up_the_list(check, staff_app, staff_conv, sample):
    staff_app.state.calls = plug.Calls(
        [
            *staff_app.state.calls.bots.values(),
            plug.Loaded("sample_bot", replace(DESCRIBED, time_limit=0.2), WithCases(slow=2)),
        ]
    )
    store = staff_conv.store
    accounts.create(
        store, BOSS, "dr.both", "dr.both", ["doctor"], PW, job_title="medical_officer", works_in=["paediatrics", SAMPLE]
    )
    c = TestClient(staff_app)
    c.post(V2 + "/auth/login", json={"username": "dr.both", "password": PW})
    started = time.monotonic()
    got = c.get(V2 + "/cases")
    check(
        "the list still loads, without its cases",
        (got.status_code, [r for r in got.json() if r["programme"] == SAMPLE]),
        (200, []),
    )
    check("within its time limit", time.monotonic() - started < 1.5, True)


def test_old_and_new_case_addresses(check, staff_app, staff_conv):
    c = TestClient(staff_app, follow_redirects=False)
    got = c.get("/cases/P-0001")
    check(
        "a case's own address opens it on Triage Cases",
        (got.status_code, got.headers["location"]),
        (302, "/admin?id=P-0001"),
    )


# ---- on WhatsApp: a stopped family, and the chatbot's own alerts ---------------------------------


@pytest.fixture
def phone(tmp_path, monkeypatch, sample):
    bot = WithCases()
    p = Phone(tmp_path, monkeypatch, bot=bot, bots=[(DESCRIBED, bot)])
    registered_for(p.store, PHONE, {"paediatrics", SAMPLE})
    p.store.set_consent(PHONE, SAMPLE, "agreed")
    p.say("hi")
    p.say("2")
    return p


def test_its_alerts(check, phone):
    phone.bot.raise_alert = True
    phone.say("chest pain")
    alerts = [a for a in phone.store.alerts() if a["kind"] == "bot_alert"]
    check("filed under its programme, linked to its case", [(a["programme"], a["case_ref"], a["title"]) for a in alerts],
          [(SAMPLE, "S-0001", "Red outcome: phone the family")])  # fmt: skip
    rows = audit_log.rows(
        phone.store, plug.Calls([*paediatric_calls(phone.store).bots.values(), plug.Loaded("s", DESCRIBED, phone.bot)])
    )
    check("in the Audit Log by number and programme", [r["detail"] for r in rows if r["action"] == "bot_alert"],
          ["Chatbot raised an alert on case S-0001 (Sample)"])  # fmt: skip
    phone.say("still pain")
    check("raised once", len([a for a in phone.store.alerts() if a["kind"] == "bot_alert"]), 1)


def test_a_stopped_family_is_not_handed_to_it(check, phone):
    """Stopped from its case (as staff do): told once in its chatbot's words, then kept, not
    answered, and the chatbot is not given the messages."""
    from shalamar import cases

    case = cases.Case(SAMPLE, "c1", cases.number_of(phone.store, SAMPLE, "c1"))
    reach = cases.Reach(phone.store.family_of("whatsapp", PHONE), "whatsapp", PHONE)
    staff_actions.stop(phone.store, case, reach, DESCRIBED, None, by="Dr")
    check("told in its own words", [q["text"] for q in phone.store.take_outbox("whatsapp")], [DESCRIBED.stopped_line])
    before = list(phone.bot.seen)
    check("told again, in its own words", phone.say("are you there"), [DESCRIBED.stopped_line])
    check("the chatbot is not given it", phone.bot.seen, before)
    kept = phone.store.db.execute("SELECT text FROM message WHERE direction='in' ORDER BY id DESC LIMIT 1").fetchone()[
        0
    ]
    check("it is kept for staff", kept, "are you there")
    staff_actions.resume(phone.store, case, reach, DESCRIBED, by="Dr")
    check("told it is back", [q["text"] for q in phone.store.take_outbox("whatsapp")], [DESCRIBED.resumed_line])
    check("answered again", phone.say("hello again") != [], True)
