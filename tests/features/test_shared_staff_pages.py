"""The staff pages for any chatbot, through the platform alone with stand-in chatbots (standin.py):
the case list and case page, the shared case actions, alerts, pausing for everyone, the Audit Log
and removing a family.

    uv run pytest tests/features/test_shared_staff_pages.py
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE
from standin import SAMPLE

from shalamar import accounts, audit_log, numbers, plug, router, web

V2 = "/api/v2"
PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}


@pytest.fixture
def portal(phone, tmp_path):
    """The staff pages on the family's database, with the stand-ins; the family talking to Sample."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>")
    app = web.create_app(phone.store, chatbots=phone.loaded, frontend_dist=dist)
    for username, works in (("dr.sample", ["sample"]), ("dr.other", ["other"])):
        out = accounts.create(phone.store, BOSS, username, username, ["doctor"], PW, job_title="medical_officer",
                              works_in=works)  # fmt: skip
        assert out.get("ok"), out
    accounts.create(phone.store, BOSS, "admin", "Admin", ["system_admin"], PW, works_in=["sample", "other"])
    for username, works in (("lead.sample", ["sample"]), ("lead.both", ["sample", "other"])):
        accounts.create(phone.store, BOSS, username, username, ["programme_lead"], PW, works_in=works)
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")
    phone.say("chest pain")

    def signed_in(username: str) -> TestClient:
        c = TestClient(app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PW}).status_code == 200
        return c

    return phone, app, signed_in


def test_the_case_list_shows_only_what_the_platform_makes(check, portal):
    _phone, _app, signed_in = portal
    rows = signed_in("dr.sample").get(V2 + "/cases").json()
    check("its case, by its own prefix", [r["id"] for r in rows], ["S-0001"])
    row = rows[0]
    check("initials, last four digits and its outcome", (row["patient"], row["who"], row["outcome"]),
          ("Z.T.", "•••" + PHONE[-4:], {"id": "emergency", "label": "Go to emergency", "colour": "red"}))  # fmt: skip
    check("no words of the chatbot's in the list", "chest pain" in " ".join(str(v) for v in row.values()), False)
    check("staff of another programme see none", signed_in("dr.other").get(V2 + "/cases").json(), [])


def test_the_case_page_in_the_shared_shape(check, portal):
    phone, app, signed_in = portal
    c = signed_in("dr.sample")
    got = c.get(V2 + "/cases/S-0001")
    check("opens", (got.status_code, got.json()["sections"][0]["heading"]), (200, "What it heard"))
    check("another programme's staff get 404", signed_in("dr.other").get(V2 + "/cases/S-0001").status_code, 404)
    rows = audit_log.rows(phone.store, app.state.calls)
    check("opening it is in the Audit Log by number and programme",
          [r["detail"] for r in rows if r["action"] == "case_viewed"], ["Opened case S-0001 (Sample)"])  # fmt: skip


def test_the_shared_case_actions(check, portal):
    phone, app, signed_in = portal
    c = signed_in("dr.sample")
    check("stop, with an agreed message", c.post(V2 + "/cases/S-0001/stop", json={"message": "call"}).status_code, 200)
    check("the family is told in its chatbot's words", [q["text"] for q in phone.store.take_outbox("whatsapp")],
          [SAMPLE.stopped_line, "Shalamar staff will call you."])  # fmt: skip
    before = list(phone.bots["sample"].seen[PHONE])
    check("a stopped family is told again, in its words", phone.say("are you there"), [SAMPLE.stopped_line])
    check("and the chatbot is not given it", phone.bots["sample"].seen[PHONE], before)
    check("resume", c.post(V2 + "/cases/S-0001/resume", json={}).status_code, 200)
    check("told it is back", [q["text"] for q in phone.store.take_outbox("whatsapp")], [SAMPLE.resumed_line])
    check("take", c.post(V2 + "/cases/S-0001/assignment/take", json={}).status_code, 200)
    check("review", c.post(V2 + "/cases/S-0001/assignment/review", json={"note": "seen"}).status_code, 200)
    words = sorted(r["detail"] for r in audit_log.rows(phone.store, app.state.calls)
                   if r["action"] in ("case_taken", "case_reviewed"))  # fmt: skip
    check("in the Audit Log by number and programme", words,
          ["Marked case S-0001 reviewed (Sample): seen", "Took case S-0001 (Sample)"])  # fmt: skip


def test_a_review_note_is_read_by_the_programmes_lead_and_hidden_from_administrators(check, portal):
    phone, _app, signed_in = portal
    phone.bots["sample"].case_subject = lambda ref: "the-patients-id"  # filed under the patient, not the family
    said = "Zainab is better"
    doctor = signed_in("dr.sample")
    doctor.post(V2 + "/cases/S-0001/assignment/take", json={})
    sent = doctor.post(V2 + "/cases/S-0001/assignment/review", json={"note": said})
    check("reviewed", sent.status_code, 200)

    def details(username):
        entries = signed_in(username).get(V2 + "/audit").json()["entries"]
        return [e["detail"] for e in entries if e["action"] == "case_reviewed"]

    line = "Marked case S-0001 reviewed (Sample)"
    check("the programme's lead reads the note", details("lead.sample"), [f"{line}: {said}"])
    check("an administrator reads that it was reviewed", details("admin"), [line])
    check("nor is it in their export", said in signed_in("admin").get(V2 + "/audit/export.csv").text, False)
    check("a lead cannot export", signed_in("lead.sample").get(V2 + "/audit/export.csv").status_code, 403)


def test_alerts_go_to_their_programmes_staff(check, portal):
    _phone, _app, signed_in = portal
    titles = [a["title"] for a in signed_in("dr.sample").get(V2 + "/alerts").json()["alerts"]]
    check("its staff see it", "Red outcome: phone the family" in titles, True)
    others = [a["title"] for a in signed_in("dr.other").get(V2 + "/alerts").json()["alerts"]]
    check("another programme's do not", "Red outcome: phone the family" in others, False)
    alert = next(a for a in signed_in("dr.sample").get(V2 + "/alerts").json()["alerts"] if a["kind"] == "bot_alert")
    check("it links to its case", alert["case"], "S-0001")


def test_system_alerts_go_to_administrators(check, portal):
    phone, _app, signed_in = portal
    store = phone.store
    router.alert_programmes(store, [], "error", router.COULD_NOT_ANSWER, level="bad", key="nobody's")
    for programme in ("sample", "gone"):  # "gone" is not on the number
        store.add_alert("bot_left_out", f"{programme} is switched off", programme=programme)

    def titles(username: str) -> set[str]:
        return {a["title"] for a in signed_in(username).get(V2 + "/alerts").json()["alerts"]}

    system = {router.COULD_NOT_ANSWER, "sample is switched off", "gone is switched off"}
    check("the system's alerts and no family's case", titles("admin"), system)
    check("its own staff still see that it is off", titles("dr.sample") & system, {"sample is switched off"})
    check("staff of another chatbot see none of them", titles("dr.other") & system, set())

    signed_in("admin").post(V2 + "/alerts/seen", json={})
    check("an administrator marks only the system's seen", signed_in("admin").get(V2 + "/alerts").json()["unseen"], 0)
    check("the clinical ones stay unseen", signed_in("dr.sample").get(V2 + "/alerts").json()["unseen"] > 0, True)
    accounts.create(store, BOSS, "desk", "Desk", ["registration_officer"], PW, works_in=["sample"])
    check("registry staff get none of these", titles("desk"), set())


def test_a_number_no_chatbot_is_known_for_goes_to_registry_staff(check, portal):
    phone, _app, signed_in = portal
    store = phone.store
    accounts.create(store, BOSS, "desk", "Desk", ["registration_officer"], PW, works_in=["sample"])
    stranger = "923000008888"
    router.alert_programmes(store, [], "send_failed", "Not delivered", level="bad", sender_id=stranger, key="x")

    def got(username: str) -> list[tuple[str, str]]:
        alerts = signed_in(username).get(V2 + "/alerts").json()["alerts"]
        return [(a["family"], a["phone"]) for a in alerts if a["kind"] == "send_failed"]

    check("with the number, to phone it", got("desk"), [("•••8888", stranger)])
    check("administrators too: they have the registry", got("admin"), [("•••8888", stranger)])
    check("doctors and programme leads do not see it", (got("dr.sample"), got("lead.both")), ([], []))
    signed_in("dr.sample").post(V2 + "/alerts/seen", json={})
    check("nor mark it seen", signed_in("desk").get(V2 + "/alerts").json()["unseen"], 1)
    others = [a["phone"] for a in signed_in("dr.sample").get(V2 + "/alerts").json()["alerts"]]
    check("no other alert gives a number", set(others), {""})


def test_pausing_for_everyone(check, portal):
    phone, _app, signed_in = portal
    c = signed_in("admin")
    check("paused", c.post(V2 + "/system/pause", json={"reason": "maintenance", "note": ""}).status_code, 200)
    check("System status says so", bool(c.get(V2 + "/system/status").json()["pause"]["paused"]), True)
    check("back on", c.delete(V2 + "/system/pause").status_code, 200)
    acts = [r["action"] for r in phone.store.db.execute("SELECT action FROM audit")]
    check("both in the Audit Log", ("paused_all" in acts, "resumed_all" in acts), (True, True))


def test_removing_a_family(check, portal):
    phone, _app, _signed_in = portal
    out = numbers.remove_family(phone.store, {"username": "admin", "name": "Admin"}, PHONE)
    check("removed", out.get("ok"), True)
    left = {t: phone.store.db.execute(f"SELECT COUNT(*) FROM {t} WHERE phone=?", (PHONE,)).fetchone()[0]  # noqa: S608
            for t in ("enrolment", "consent", "route", "household_phone")}  # fmt: skip
    check("its registration, consent and routing are gone", left, dict.fromkeys(left, 0))
    check("its messages too", phone.store.db.execute("SELECT COUNT(*) FROM message").fetchone()[0], 0)
    rows = audit_log.rows(phone.store, plug.Calls(phone.loaded))
    forgotten = next(r for r in rows if r["action"] == "family_forgotten")
    check("the Audit Log keeps the removal, by a removed family", forgotten["family"], audit_log.REMOVED_FAMILY)
    check("and stays sealed", phone.store.verify_audit()["ok"], True)


# ---- no words of a case's own on the list ---------------------------------------------------------
def test_the_list_takes_values_only_and_writes_the_words_itself(check):
    from dataclasses import replace

    from standin import SAMPLE

    from shalamar import cases, plug

    d = replace(SAMPLE, steps_word=("step", "steps"), attention_reasons={"call": "Phone the family"})
    good = {"ref": "c-1", "patient": "Zara Testname", "phone": "923000007901", "state": "open",
            "outcome": None, "started_at": "2026-12-22T09:00:00+00:00", "age_months": 30, "steps": 1,
            "attention": "call", "subject_ref": "z1"}  # fmt: skip
    check("a case in values is taken", cases.row_problem(good, d), None)
    refused = {
        "a word of its own": {**good, "progress": "Zara has fever 39C"},
        "a name for who": {**good, "subject_ref": "Zara Testname"},
        "an age in words": {**good, "age_months": "two years"},
        "an age past the range": {**good, "age_months": 999},
        "a reason it did not declare": {**good, "attention": "phone Zara now"},
        "a count in words": {**good, "steps": "eight"},
        "a number that is not one": {**good, "phone": "Zara"},
        "a time that is not one": {**good, "started_at": "yesterday"},
        "anything for its own page": {**good, "extra": {"note": "x"}},
    }
    check("each refused", {k: cases.row_problem(v, d) is not None for k, v in refused.items()},
          dict.fromkeys(refused, True))  # fmt: skip
    check("the words are the platform's", (cases.age_text(30), cases.age_text(7), cases._steps(d, 1),
          cases._steps(d, 8)), ("2 yr", "7 mo", "1 step", "8 steps"))  # fmt: skip
    bad = replace(d, attention_reasons={"call": "Phone Zara on 0300 1234567"})
    check("declared words with digits are refused when it loads", plug.description_problem(bad) is not None, True)
    check("steps words must be letters", plug.description_problem(replace(d, steps_word=("st3p", "st3ps"))) is not None,
          True)  # fmt: skip


def test_a_case_in_the_wrong_shape_still_lists_without_its_details(check, portal):
    phone, _app, signed_in = portal
    bot = phone.bots["sample"]
    good = bot.cases

    def wrong():
        return [{**row, "summary": "Zara Testname has chest pain"} for row in good()]

    bot.cases = wrong
    (row,) = signed_in("dr.sample").get(V2 + "/cases").json()
    check("by its case number and colour", (row["case_number"], row["outcome"]["colour"]), ("S-0001", "red"))
    check("its last four digits", row["who"], "•••" + PHONE[-4:])
    check("its details withheld", (row["patient"], row["attention"]),
          ("?", "Details withheld: chatbot sent them in the wrong shape"))  # fmt: skip
    check("none of its words", "Zara" in " ".join(str(v) for v in row.values()), False)
    signed_in("dr.sample").get(V2 + "/cases")
    alerts = [a for a in phone.store.alerts() if a["kind"] == "cases_wrong_shape"]
    check("its staff alerted, once a day", [(a["programme"], a["title"]) for a in alerts],
          [("sample", "The Sample chatbot sent cases in the wrong shape: their details are withheld")])  # fmt: skip


def test_withdrawing_a_family_from_the_study(check, portal):
    phone, app, signed_in = portal
    refused = [signed_in(u).post(V2 + "/cases/S-0001/withdraw", json={}).status_code for u in ("dr.sample", "admin")]
    check("not by a doctor or an administrator", refused, [403, 403])
    c = signed_in("lead.sample")
    check("withdrawn", c.post(V2 + "/cases/S-0001/withdraw", json={}).status_code, 200)
    check("their consent is withdrawn", phone.store.consent(PHONE, "sample"), "withdrawn")
    check("the other programme's is not", phone.store.consent(PHONE, "other"), "agreed")
    (row,) = c.get(V2 + "/cases").json()
    check("the list says when", row["withdrawn_at"] is not None, True)
    from shalamar.router import Outbox

    check("nothing more is sent for it", Outbox(phone.router, "sample").send(PHONE, []), False)
    rows = audit_log.rows(phone.store, app.state.calls)
    check(
        "in the Audit Log, by case number", [r["detail"] for r in rows if r["action"] == "study_withdrawn"], ["S-0001"]
    )
    phone.store.set_family_read_aloud(PHONE, False)  # asked about voice notes long ago
    check("if they write again, its consent is asked again", phone.say("hello")[-1], SAMPLE.consent)


def test_a_withdrawal_is_recorded_even_when_the_chatbots_clean_up_fails(check, phone):
    """Review A12: the chatbot's `withdrawn` hook failing must not leave the withdrawal unrecorded,
    nor the Audit Log claiming its clean-up worked."""
    from types import SimpleNamespace

    import pytest

    from shalamar import staff_actions

    phone.ready({"sample"})
    case = SimpleNamespace(programme="sample", number="S-0001", id="x", logged=False)

    def boom(numbers):
        raise RuntimeError("its store is locked")

    with pytest.raises(RuntimeError):
        staff_actions.withdraw(phone.store, case, ("h1", "whatsapp", PHONE), "dr.sample", withdrawn=boom)
    check("the consent is still withdrawn", phone.store.consent(PHONE, "sample"), "withdrawn")
    (entry,) = phone.store.db.execute("SELECT detail FROM audit WHERE action='study_withdrawn'").fetchall()
    check("recorded, saying the clean-up failed", "clean-up (its check-ins and reminders) failed" in entry[0], True)


def test_removing_a_family_tells_each_chatbot_that_keeps_its_own_records(check, portal, monkeypatch):
    """Review A9: a chatbot that keeps records outside the platform's store (made with
    `make(data_dir)`) is told to remove a removed family's (its `forget` hook); one that fails is
    named in the Audit Log, and the removal still goes ahead."""
    phone, app, signed_in = portal
    told: list[list[str]] = []
    phone.bots["sample"].forget = lambda phones: told.append(phones)

    def broken(phones):
        raise RuntimeError("its files are locked")

    phone.bots["other"].forget = broken
    refused = [
        signed_in(u).post(V2 + "/registry/families/remove", json={"phone": PHONE}).status_code
        for u in ("dr.sample", "lead.both")
    ]
    check("not by a doctor or a programme lead", refused, [403, 403])
    c = signed_in("dr.sample")
    with monkeypatch.context() as patched:  # a role of the hospital's own, given the permission
        patched.setattr("shalamar.accounts.allowed", lambda user, permission: permission == "remove_family")
        res = c.post(V2 + "/registry/families/remove", json={"phone": PHONE})
    check("nor by someone who works in only one of its chatbots, whatever their role", (res.status_code, res.json()["error"]),
          (403, "This family uses a chatbot you do not work in."))  # fmt: skip
    check("and nothing was removed", (told, phone.store.enrolment(PHONE) is not None), ([], True))
    c = signed_in("admin")
    check("removed", c.post(V2 + "/registry/families/remove", json={"phone": PHONE}).status_code, 200)
    check("the chatbot with the hook is told the family's numbers", told, [[PHONE]])
    rows = audit_log.rows(phone.store, app.state.calls)
    forgotten = next(r for r in rows if r["action"] == "family_forgotten")
    check("the one that failed is named", "not removed by: Other" in forgotten["detail"], True)


def test_a_chatbot_that_could_not_be_loaded_is_named_too(check):
    gone = plug.LeftOut("no.such.chatbot", "it is not there")
    check("its records may still be there", plug.Calls([], left_out=[gone]).forget([PHONE]), ["no.such.chatbot"])


def test_a_removal_that_fails_part_way_removes_nothing(check, phone):
    """Review A7: one chatbot's part of a removal failing must not leave a half-removed family for the
    next save to keep."""
    import pytest

    phone.ready({"sample"})

    def half(homes, phones):
        phone.store.db.execute("DELETE FROM consent WHERE phone=?", (PHONE,))
        raise RuntimeError("its table is missing")

    phone.store.on_forget(half)
    with pytest.raises(RuntimeError):
        phone.store.forget_phone(PHONE)
    phone.store.db.commit()  # the next save, by anyone
    check("the family is all still there", phone.store.consent(PHONE, "sample"), "agreed")
