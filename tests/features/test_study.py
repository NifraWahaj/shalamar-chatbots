"""The study of any chatbot (src/shalamar/study.py): doctors enter their own triage and findings on its
cases, in its own results, and programme leads download its de-identified case data. Made-up words.

    uv run pytest tests/features/test_study.py
"""

import csv
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE

from shalamar import accounts, audit_log, numbers, plug, web
from shalamar.plug import Outcome, Study, description_problem

PASSWORD = "platform test pw"
STUDY = Study(columns=("days", "result", "sure"), hospital={"stayed": "Stayed in hospital", "home": "Sent home"},
              written={"emergency": "red"})  # fmt: skip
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
        self.more: dict = {}
        self.bot.study_rows = lambda: [self.row(n) for n in self.bot.seen]
        self.doctor = self.signed_in("dr.sample", ["sample"])
        self.doctor.get("/api/v2/cases")
        self.lead = self.signed_in("lead", ["sample", "other"], "programme_lead")

    def row(self, number: str, **values) -> dict:
        return {"ref": f"c-{number[-4:]}", "phone": number,
                "values": {"days": 2, "result": "red", "sure": True, **values, **self.more}}  # fmt: skip

    def signed_in(self, username: str, works: list[str], role: str = "doctor") -> TestClient:
        boss = {"id": "x", "username": "boss", "name": "Boss"}
        job = "medical_officer" if role == "doctor" else ""
        accounts.create(self.store, boss, username, username, [role], PASSWORD, job_title=job, works_in=works)
        c = TestClient(self.app)
        assert c.post("/api/v2/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    def file(self) -> list[dict]:
        res = self.lead.get(FILE)
        assert res.status_code == 200, res.text
        return list(csv.DictReader(res.text.lstrip("\ufeff").splitlines()))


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
    check("only a programme lead downloads the case data",
          [c.get(FILE).status_code for c in (clinic.doctor, viewer, clinic.lead)], [403, 403, 200])  # fmt: skip
    clinic.phone.bots["other"].seen[PHONE] = ["hello"]
    other.get("/api/v2/cases")
    check("a chatbot that declares no study has neither",
          (other.get("/api/v2/cases/O-0001").json()["study"], other.get("/api/v2/cases/O-0001/study").status_code,
           other.post("/api/v2/cases/O-0001/study", json={"findings": "x"}).status_code,
           clinic.lead.get("/api/v2/programmes/other/study.csv").status_code), (False, 404, 404, 404))  # fmt: skip
    check("the pages know which have one",
          {p["id"]: p["study"] for p in clinic.lead.get("/api/v2/programmes").json()}, {"sample": True, "other": False})  # fmt: skip

    def broken(*_):
        raise RuntimeError("broke")

    clinic.bot.study_rows = clinic.bot.case = broken
    check("one that fails says so, and only there",
          (clinic.lead.get(FILE).status_code, clinic.doctor.get(f"{CASE}/study").status_code,
           other.get("/api/v2/cases/O-0001").status_code), (503, 503, 200))  # fmt: skip


def test_the_case_data(check, clinic):
    clinic.doctor.post(f"{CASE}/study", json={"outcome": "emergency", "findings": "=1+1", "hospital": "stayed"})
    first, second = clinic.file()
    check("a code for each patient, its columns, and what the doctor entered", first,
          {"study_code": "K001", "check_number": "1", "days": "2", "result": "red", "sure": "yes",
           "doctor_result": "red", "doctor_findings": "'=1+1", "hospital_outcome": "stayed"})  # fmt: skip
    check("blank where nothing was entered", (second["study_code"], second["doctor_result"]), ("K002", ""))
    entries = audit_log.rows(clinic.store, plug.Calls(clinic.phone.loaded))
    check("each download is in the Audit Log", next(e["detail"] for e in entries if e["action"] == "study_exported"),
          "Sample: 2 cases")  # fmt: skip
    for what, more in {
        "a phone number": {"days": "0300 1234567"},
        "a phone number as a number": {"days": 923001234567},
        "a date": {"days": "2026-12-23"},
        "more than a short answer": {"days": "x" * 301},
        "a column it does not declare": {"name": "Zara"},
        "one of the doctor's own columns": {"doctor_result": "red"},
        "a list": {"days": [1]},
    }.items():
        clinic.more = more
        res = clinic.lead.get(FILE)
        check(f"nothing goes out with {what} in it", (res.status_code, "Not downloaded" in res.json()["error"]),
              (400, True))  # fmt: skip


def test_who_is_left_out(check, clinic):
    store = clinic.store
    codes = lambda: [r["study_code"] for r in clinic.file()]  # noqa: E731
    check("both are in it", codes(), ["K001", "K002"])
    clinic.lead.post(f"{CASE}/withdraw", json={})
    check("a withdrawn family is left out; the other keeps its code", codes(), ["K002"])
    store.set_consent(PHONE, "sample", "declined")
    check("and still, if they are asked again and say no", codes(), ["K002"])
    store.set_consent(PHONE, "sample", "agreed")
    check("asked about the study again: out until they answer", codes(), ["K002"])
    store.set_study(PHONE, "sample", True)
    check("back, with the same code, if they say yes", codes(), ["K001", "K002"])
    store.set_study(PHONE, "sample", False)
    check("a no to the study alone leaves them out too", codes(), ["K002"])
    store.set_study(PHONE, "sample", True)
    clinic.doctor.post(f"{CASE}/study", json={"findings": "Swollen."})
    numbers.remove_family(store, {"username": "ada"}, PHONE)
    check("removed: what the doctor found goes too", store.doctor_finding("sample", "c-7901"), None)
    del clinic.bot.seen[PHONE]
    third = "923000007903"
    clinic.phone.ready({"sample"}, third)
    clinic.bot.seen[third] = ["hello"]
    check("and their code is never given to another", codes(), ["K002", "K003"])


def test_a_study_that_cannot_be_used_leaves_the_chatbot_out(check):
    def problem(**more) -> str:
        return description_problem(replace(STUDIED, study=replace(STUDY, **more))) or ""

    check("the made-up one is fine", problem(), "")
    for what, more in {
        "a column twice": {"columns": ("days", "days")},
        "a column the platform writes": {"columns": ("study_code",)},
        "a column's name": {"columns": ("Days ill",)},
        "an outcome it does not have": {"written": {"yellow": "y"}},
        "two outcomes written alike": {"written": {"emergency": "home"}},
        "a label too long": {"hospital": {"stayed": "x" * 41}},
    }.items():
        check(what, problem(**more).startswith("study: "), True)
    check("no outcomes to choose from", description_problem(replace(STUDIED, outcomes=())), "study: needs outcomes, for a doctor to choose from")  # fmt: skip
