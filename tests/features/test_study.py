"""The study of any chatbot (src/shalamar/study.py): doctors enter their own triage and findings on its
cases, in its own results. Nothing of it can be downloaded from the staff pages. Made-up words.

    uv run pytest tests/features/test_study.py
"""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE

from shalamar import accounts, audit_log, clock, numbers, plug, web
from shalamar.plug import Outcome, Study, description_problem

PASSWORD = "platform test pw"
STUDY = Study(hospital={"stayed": "Stayed in hospital", "home": "Sent home"})
FOUR = (Outcome("emergency", "Go to emergency", "red"), Outcome("soon", "Within two days", "orange"),
        Outcome("week", "This week", "yellow"), Outcome("home", "Care at home", "green"))  # fmt: skip
STUDIED = replace(SAMPLE, study=STUDY, outcomes=FOUR)
CASE, FILE = "/api/v2/cases/S-0001", "/api/v2/programmes/sample/study.csv"
SECOND = "923000007902"


class Clinic:
    """The staff pages, with a chatbot that has a study beside one that has none."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.phone = Phone(tmp_path, monkeypatch, (STUDIED, OTHER))
        self.store = self.phone.store
        (tmp_path / "dist" / "assets").mkdir(parents=True)
        self.app = web.create_app(self.store, chatbots=self.phone.loaded, frontend_dist=tmp_path / "dist")
        self.bot = self.phone.bots["sample"]
        for number in (PHONE, SECOND):
            self.phone.ready({"sample", "other"}, number)
            self.bot.seen[number] = ["chest pain"]
        self.bot.done.add(PHONE)
        self.doctor = self.signed_in("dr.sample", ["sample"])
        self.doctor.get("/api/v2/cases")
        self.lead = self.signed_in("lead", ["sample", "other"], "programme_lead")

    def signed_in(self, username: str, works: list[str], role: str = "doctor") -> TestClient:
        boss = {"id": "x", "username": "boss", "name": "Boss"}
        job = "medical_officer" if role == "doctor" else ""
        accounts.create(self.store, boss, username, username, [role], PASSWORD, job_title=job, works_in=works)
        c = TestClient(self.app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c


@pytest.fixture
def clinic(tmp_path, monkeypatch):
    c = Clinic(tmp_path, monkeypatch)
    yield c
    c.store.close()


ASSESS = "/api/v2/assess"


def test_a_doctor_enters_their_own_triage_blind(check, clinic, monkeypatch):
    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 22))  # the stand-in's cases start then
    assessor = clinic.signed_in("dr.blind", ["sample"], "study_assessor")
    forms = assessor.get(f"{ASSESS}/forms").json()
    check("the page offers the chatbot's own results and its list of what happened",
          [(f["programme"], [o["label"] for o in f["outcomes"]], [h["label"] for h in f["hospital"]]) for f in forms],
          [("sample", ["Go to emergency", "Within two days", "This week", "Care at home"],
            ["Stayed in hospital", "Sent home"])])  # fmt: skip
    found = assessor.get(ASSESS, params={"q": "s-0001"}).json()["found"]
    check("found by case number", [f["case_number"] for f in found], ["S-0001"])
    check("with nothing of what the chatbot decided", set(found[0]),
          {"case_number", "programme", "programme_name", "patient", "age", "who", "relation", "started_at", "recorded"})  # fmt: skip
    check("found by the number alone", [f["case_number"] for f in assessor.get(ASSESS, params={"q": "01"}).json()["found"]], ["S-0001"])  # fmt: skip
    check("found by the number's last four digits", [f["case_number"] for f in assessor.get(ASSESS, params={"q": "7902"}).json()["found"]], ["S-0002"])  # fmt: skip
    listed = assessor.get(ASSESS).json()
    check("opened with no search: today's patients", (listed["today"], sorted(f["case_number"] for f in listed["found"])), (True, ["S-0001", "S-0002"]))  # fmt: skip
    check("too short a search is refused", assessor.get(ASSESS, params={"q": "s"}).status_code, 400)
    sent = {"outcome": "soon", "findings": " Swollen. ", "hospital": "home"}
    check("saved", assessor.post(f"{ASSESS}/S-0001", json=sent).json(), {"ok": True, "case_number": "S-0001"})
    mine = assessor.get(ASSESS, params={"q": "S-0001"}).json()["found"][0]["recorded"]
    check("the assessor sees what they recorded", (mine["by"], mine["mine"], mine["outcome"], mine["findings"]), ("dr.blind", True, "soon", "Swollen."))  # fmt: skip
    other = clinic.signed_in("dr.blind2", ["sample"], "study_assessor")
    theirs = other.get(ASSESS, params={"q": "S-0001"}).json()["found"][0]["recorded"]
    check("another assessor only that it is recorded", (theirs["by"], theirs["mine"], theirs["outcome"]), ("dr.blind", False, None))  # fmt: skip
    check("and can't edit it", other.post(f"{ASSESS}/S-0001", json=sent).status_code, 403)
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    accounts.create(clinic.store, boss, "dr.twin", "dr.blind", ["study_assessor"], PASSWORD, works_in=["sample"])
    twin = TestClient(clinic.app)
    twin.post("/api/v2/auth/login", json={"username": "dr.twin", "password": PASSWORD})
    check("nor can someone with the same name", (twin.get(ASSESS, params={"q": "S-0001"}).json()["found"][0]["recorded"]["mine"], twin.post(f"{ASSESS}/S-0001", json=sent).status_code), (False, 403))  # fmt: skip
    check("the one who recorded it can", assessor.post(f"{ASSESS}/S-0001", json={**sent, "outcome": "week"}).status_code, 200)  # fmt: skip
    box = clinic.doctor.get(f"{CASE}/study").json()
    check("the case page shows it beside the chatbot's, read only",
          (box["chatbot"]["id"], box["doctor"]["outcome"]["colour"], box["doctor"]["findings"], box["doctor"]["by"]),
          ("emergency", "yellow", "Swollen.", "dr.blind"))  # fmt: skip
    check("nobody changes it from the case page", [c.post(f"{CASE}/study", json=sent).status_code for c in (clinic.doctor, clinic.lead)], [405, 405])  # fmt: skip
    entries = audit_log.rows(clinic.store, plug.Calls(clinic.phone.loaded))
    check("each save is in the Audit Log, never the findings",
          [e["detail"] for e in entries if e["action"] == "doctor_findings"],
          ["Clinician triage for case S-0001 (Sample): This week (was Within two days)",
           "Clinician triage for case S-0001 (Sample): Within two days"])  # fmt: skip
    for wrong in ({"outcome": "yellow"}, {"outcome": "soon", "hospital": "admitted"}, {"findings": "x"}):
        check(f"refused: {wrong}", assessor.post(f"{ASSESS}/S-0002", json=wrong).status_code, 400)


def test_only_a_blind_assessor_uses_the_page(check, clinic):
    viewer = clinic.signed_in("viewer", ["sample"], "viewer")
    for who, c in (("a doctor", clinic.doctor), ("a lead", clinic.lead), ("a viewer", viewer)):
        check(f"{who} is refused", (c.get(ASSESS, params={"q": "S-0001"}).status_code,
              c.post(f"{ASSESS}/S-0001", json={"outcome": "soon"}).status_code), (403, 403))  # fmt: skip
    assessor = clinic.signed_in("dr.blind", ["sample"], "study_assessor")
    check("an assessor can't open cases, alerts or the Audit Log",
          [assessor.get(u).status_code for u in ("/api/v2/cases", CASE, f"{CASE}/study", "/api/v2/audit")],
          [403, 403, 403, 403])  # fmt: skip
    boss = {"id": "x", "username": "boss", "name": "Boss"}
    both = accounts.create(
        clinic.store, boss, "both", "Both", ["study_assessor", "doctor"], PASSWORD, works_in=["sample"]
    )
    check(
        "nobody is given a role that shows results as well", "see the chatbot's result" in both.get("error", ""), True
    )
    staff = next(s for s in clinic.store.staff_list() if s["username"] == "dr.blind")
    changed = accounts.change(clinic.store, boss, staff["id"], chosen=["study_assessor", "viewer"])
    check("nor later", "see the chatbot's result" in changed.get("error", ""), True)
    clinic.store.update_staff(staff["id"], role="study_assessor,viewer")  # as if the database were changed by hand
    check("and the page refuses such an account anyway", assessor.get(ASSESS, params={"q": "S-0001"}).status_code, 403)


def test_who_may_and_for_which_chatbots(check, clinic):
    viewer, other = clinic.signed_in("viewer", ["sample"], "viewer"), clinic.signed_in("dr.other", ["other"])
    check("anyone who may read the case reads it", viewer.get(f"{CASE}/study").json()["doctor"], None)
    check("nobody downloads the case data, not even a programme lead",
          [c.get(FILE).status_code for c in (clinic.doctor, viewer, clinic.lead)], [404, 404, 404])  # fmt: skip
    clinic.phone.bots["other"].seen[PHONE] = ["hello"]
    other.get("/api/v2/cases")
    check("a chatbot that declares no study has neither",
          (other.get("/api/v2/cases/O-0001").json()["study"], other.get("/api/v2/cases/O-0001/study").status_code,
           other.post("/api/v2/cases/O-0001/study", json={"findings": "x"}).status_code), (False, 404, 405))  # fmt: skip

    def broken(*_):
        raise RuntimeError("broke")

    clinic.bot.case = broken
    check("one that fails says so, and only there",
          (clinic.doctor.get(f"{CASE}/study").status_code, other.get("/api/v2/cases/O-0001").status_code), (503, 200))  # fmt: skip


def test_who_is_in_the_study_is_kept_on_the_server(check, clinic):
    store = clinic.store
    store.set_study(PHONE, "sample", True)
    store.set_study(SECOND, "sample", False)
    check("each number's answer to the study question", (store.study(PHONE, "sample"), store.study(SECOND, "sample")),
          (True, False))  # fmt: skip
    clinic.lead.post(f"{CASE}/withdraw", json={})
    check("a family withdrawn by staff is recorded as such", store.consent(PHONE, "sample"), "withdrawn")
    clinic.signed_in("dr.blind", ["sample"], "study_assessor").post(f"{ASSESS}/S-0001", json={"outcome": "home"})
    numbers.remove_family(store, {"username": "ada"}, PHONE)
    check("removed: what the doctor found goes too", store.doctor_finding("sample", "c-7901"), None)


def test_a_study_that_cannot_be_used_leaves_the_chatbot_out(check):
    def problem(**more) -> str:
        return description_problem(replace(STUDIED, study=replace(STUDY, **more))) or ""

    check("the made-up one is fine", problem(), "")
    for what, more in {
        "a hospital outcome's name": {"hospital": {"Stayed in": "Stayed"}},
        "a label too long": {"hospital": {"stayed": "x" * 41}},
    }.items():
        check(what, problem(**more).startswith("study: "), True)
    check("no outcomes to choose from", description_problem(replace(STUDIED, outcomes=())), "study: needs outcomes, for a doctor to choose from")  # fmt: skip
