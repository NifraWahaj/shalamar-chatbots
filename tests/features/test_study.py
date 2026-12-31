"""The study of any chatbot (src/shalamar/study.py): doctors enter their own triage and findings on its
cases, in its own results. Nothing of it can be downloaded from the staff pages. Made-up words.

    uv run pytest tests/features/test_study.py
"""

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE

from shalamar import accounts, audit_log, numbers, plug, web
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


def test_a_doctor_enters_their_own_triage(check, clinic):
    page = clinic.doctor.get(CASE).json()
    box = clinic.doctor.get(f"{CASE}/study").json()
    check("its case page has the box", page["study"], True)
    check("with the chatbot's own results to choose from, and its list of what happened",
          ([o["label"] for o in box["outcomes"]], [h["label"] for h in box["hospital"]]),
          (["Go to emergency", "Within two days", "This week", "Care at home"], ["Stayed in hospital", "Sent home"]))  # fmt: skip
    check(
        "beside the chatbot's result", (box["chatbot"]["id"], box["opening"], box["doctor"]), ("emergency", None, None)
    )
    clinic.bot.study_case = lambda ref: {"opening": "my arm hurts", "outcome": "week"}
    box = clinic.doctor.get(f"{CASE}/study").json()
    check("and the family's opening words, if it gives them", (box["opening"], box["chatbot"]["label"]),
          ("my arm hurts", "This week"))  # fmt: skip
    sent = {"outcome": "soon", "findings": " Swollen. ", "hospital": "home"}
    doctor = clinic.doctor.post(f"{CASE}/study", json=sent).json()["doctor"]
    check("saved", (doctor["outcome"]["colour"], doctor["findings"], doctor["hospital"]["label"], doctor["by"]),
          ("orange", "Swollen.", "Sent home", "dr.sample"))  # fmt: skip
    clinic.doctor.post(f"{CASE}/study", json={**sent, "outcome": "week"})
    entries = audit_log.rows(clinic.store, plug.Calls(clinic.phone.loaded))
    check("each save is in the Audit Log, never the findings",
          [e["detail"] for e in entries if e["action"] == "doctor_findings"],
          ["Clinician triage for case S-0001 (Sample): This week (was Within two days)",
           "Clinician triage for case S-0001 (Sample): Within two days"])  # fmt: skip
    for wrong in ({"outcome": "yellow"}, {"hospital": "admitted"}, {"findings": "  "}):
        check(f"refused: {wrong}", clinic.doctor.post(f"{CASE}/study", json=wrong).status_code, 400)


def test_who_may_and_for_which_chatbots(check, clinic):
    viewer, other = clinic.signed_in("viewer", ["sample"], "viewer"), clinic.signed_in("dr.other", ["other"])
    check("anyone who may read the case reads it", viewer.get(f"{CASE}/study").json()["can_enter"], False)
    check("only a doctor of that programme writes it",
          [c.post(f"{CASE}/study", json={"outcome": "soon"}).status_code for c in (viewer, other)], [403, 404])  # fmt: skip
    check("nobody downloads the case data, not even a programme lead",
          [c.get(FILE).status_code for c in (clinic.doctor, viewer, clinic.lead)], [404, 404, 404])  # fmt: skip
    clinic.phone.bots["other"].seen[PHONE] = ["hello"]
    other.get("/api/v2/cases")
    check("a chatbot that declares no study has neither",
          (other.get("/api/v2/cases/O-0001").json()["study"], other.get("/api/v2/cases/O-0001/study").status_code,
           other.post("/api/v2/cases/O-0001/study", json={"findings": "x"}).status_code), (False, 404, 404))  # fmt: skip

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
    clinic.doctor.post(f"{CASE}/study", json={"findings": "Swollen."})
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
