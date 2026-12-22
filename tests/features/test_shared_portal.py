"""One staff portal for both chatbots (src/shalamar/programmes.py, step 3a, agreed 22 Dec 2026).

    uv run pytest tests/features/test_shared_portal.py

A diabetes patient registered at the desk and let in by their own code, with the diabetes consent;
case numbers per programme; lists with initials only; each staff account sees only its
programmes; a diabetes case page whose opening is recorded; alerts for Tier 3 and Tier 2-URGENT.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from diabetes_bot import DiabetesBot
from shalamar import access as acc
from shalamar import accounts, programmes, registration
from shalamar.conversation import Conversation

V2 = "/api/v2"
PASSWORD = "a long password 1"
DESK = {"id": "", "username": "desk", "name": "Desk"}
CH = "whatsapp"
NEW = "923007770001"  # a number new to the chatbot
FAMILY = "923007770002"  # a paediatric family that uses the chatbot already


def _diabetes_check(folder: Path, patient: str) -> None:
    """A diabetes check through to its outcome (answering 1 each time ends in Tier 3)."""
    bot = DiabetesBot(folder, voice=False)
    bot.handle(patient, "hi")
    for _ in range(15):
        if bot.finished(patient):
            return
        bot.handle(patient, "1")
    raise AssertionError("the diabetes check did not finish")


def _family(store, conv) -> None:
    """A paediatric family through its code, language and consent, with a check started."""
    out = registration.register(store, DESK, FAMILY, "", [{"name": "Zara Khan", "dob": "2024-01-01", "mr": "P-77"}])
    for said in (out["codes"][0]["code"], "English", "I agree", "yes", "cough"):
        conv.handle(CH, FAMILY, said)


def test_a_diabetes_patient_is_registered_and_let_in_by_their_own_code(check, staff_conv):
    store = staff_conv.store
    out = programmes.register_patient(store, DESK, "0300 7770001", "Amna Bibi", "DM-1")
    check("registered with a code to give", bool(out.get("ok")) and len(out["code"]) == acc.OTP_DIGITS, True)
    check("the number may use diabetes only", store.programmes(NEW), {"diabetes"})
    check(
        "the same MR twice is refused",
        "already registered"
        in programmes.register_patient(store, DESK, "03007770009", "Someone", "dm-1").get("error", ""),
        True,
    )

    conv = Conversation(staff_conv.engine, store, require_enrolment=True)
    conv.handle(CH, NEW, out["code"])
    check("the code lets the number in", acc.state_of(store.enrolment(NEW)), acc.ACTIVE)
    conv.handle(CH, NEW, "English")
    asked = conv.handle(CH, NEW, "hello")
    said = " ".join(r.text or "" for r in asked)
    check("the consent speaks of the patient's care, not a child's", "your care will not change" in said, True)
    check("no child is mentioned", "child" in said.lower(), False)
    agreed = conv.handle(CH, NEW, "I agree")
    check(
        "agreeing gives the thanks only (the menu follows)",
        [r.text for r in agreed],
        [programmes.CONSENT_DIABETES["thanks"]],
    )
    check("consent recorded", store.enrolment(NEW)["consent"], "agreed")


def test_a_number_that_uses_the_chatbot_needs_no_code(check, staff_conv):
    store, conv = staff_conv.store, staff_conv
    _family(store, conv)
    out = programmes.register_patient(store, DESK, FAMILY, "Saima Khan", "DM-2")
    check("no code", out["code"], "")
    check("both programmes", store.programmes(FAMILY), {"paediatrics", "diabetes"})
    check("the patient can use it at once", programmes.patient_rows(store, FAMILY)[0]["code_state"], "active")
    check(
        "the registry shows the patient",
        [f["patients"][0]["name"] for f in registration.families(store) if f["phone"] == FAMILY],
        ["Saima Khan"],
    )


def test_case_numbers_initials_alerts_and_who_sees_what(check, staff_conv):
    store, conv = staff_conv.store, staff_conv
    _family(store, conv)
    programmes.register_patient(store, DESK, NEW, "Amna Bibi", "DM-1")
    folder = Path(store.path).parent
    _diabetes_check(folder, NEW)
    programmes.diabetes_alert(store, programmes.records(store).latest(NEW))

    admin = {"roles": ["system_admin"], "programmes": ["paediatrics"]}
    rows = programmes.case_list(store, conv.engine, admin)
    by = {r["programme"]: r for r in rows}
    check("an administrator sees both programmes", set(by), {"paediatrics", "diabetes"})
    check("paediatric case number", by["paediatrics"]["case_number"].startswith("P-"), True)
    check("diabetes case number", by["diabetes"]["case_number"], "D-0001")
    check("initials, not names", (by["paediatrics"]["child"], by["diabetes"]["child"]), ("Z.K.", "A.B."))
    check("no MR number in the list", {r["mr"] for r in rows}, {None})
    check("the diabetes outcome in words", by["diabetes"]["outcome_label"], "Tier 3: emergency")
    again = programmes.case_list(store, conv.engine, admin)
    check("numbers never change", [r["case_number"] for r in again], [r["case_number"] for r in rows])

    nurse = {"roles": ["doctor"], "programmes": ["paediatrics"]}
    diab = {"roles": ["doctor"], "programmes": ["diabetes"]}
    check(
        "paediatric staff see paediatric cases only",
        {r["programme"] for r in programmes.case_list(store, conv.engine, nurse)},
        {"paediatrics"},
    )
    check(
        "diabetes staff see diabetes cases only",
        {r["programme"] for r in programmes.case_list(store, conv.engine, diab)},
        {"diabetes"},
    )

    alerts = store.alerts(programmes={"diabetes"})
    check(
        "a red alert for a Tier 3 diabetes outcome",
        [(a["kind"], a["level"]) for a in alerts],
        [("diabetes_emergency", "bad")],
    )
    check(
        "not shown to paediatric staff",
        [a for a in store.alerts(programmes={"paediatrics"}) if a["programme"] == "diabetes"],
        [],
    )
    programmes.diabetes_alert(store, programmes.records(store).latest(NEW))
    check("raised once per check", len(store.alerts(programmes={"diabetes"})), 1)

    # A second patient's check, alerted before any list is read: numbers still follow the order
    # the checks started.
    other = "923007770003"
    programmes.register_patient(store, DESK, other, "Bilal Ahmed", "DM-3")
    _diabetes_check(folder, other)
    programmes.diabetes_alert(store, programmes.records(store).latest(other))
    check(
        "the next number", programmes.diabetes_number(store, programmes.records(store).latest(other)["ref"]), "D-0002"
    )

    page = programmes.diabetes_case(store, by["diabetes"]["id"])
    check(
        "the case page has the full name and MR",
        (page["patient"]["name"], page["patient"]["mr"]),
        ("Amna Bibi", "DM-1"),
    )
    check("and the rule that decided it", bool(page["rule_id"]) and page["tier"] == 4, True)


@pytest.fixture
def client(staff_app):
    def make(username: str) -> TestClient:
        c = TestClient(staff_app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    return make


def test_the_staff_api(check, client, staff_conv):
    store = staff_conv.store
    for u, roles, works in [
        ("ada", ["doctor", "front_desk", "system_admin"], ["paediatrics"]),
        ("pam", ["doctor", "front_desk"], ["paediatrics"]),
        ("dee", ["doctor"], ["diabetes"]),
    ]:
        assert accounts.create(store, DESK, u, u.title(), roles, PASSWORD, works_in=works).get("ok"), u
    pam, dee, ada = client("pam"), client("dee"), client("ada")

    res = pam.post(
        V2 + "/registry/patients", json={"phone": NEW, "name": "Amna Bibi", "mr": "DM-1", "patient_agreed": False}
    )
    check("the patient must have agreed", res.status_code, 400)
    res = pam.post(
        V2 + "/registry/patients", json={"phone": NEW, "name": "Amna Bibi", "mr": "DM-1", "patient_agreed": True}
    )
    check("registered at the desk", (res.status_code, len(res.json()["code"])), (201, acc.OTP_DIGITS))
    _diabetes_check(Path(store.path).parent, NEW)

    cases = dee.get(V2 + "/cases").json()
    check("diabetes staff see the diabetes case", [c["case_number"] for c in cases], ["D-0001"])
    check("with initials only", cases[0]["child"], "A.B.")
    ref = cases[0]["id"]
    check("paediatric staff cannot open it", pam.get(f"{V2}/diabetes/cases/{ref}").status_code, 404)
    page = dee.get(f"{V2}/diabetes/cases/{ref}")
    check("diabetes staff can", (page.status_code, page.json()["patient"]["name"]), (200, "Amna Bibi"))
    seen = store.db.execute("SELECT actor FROM audit WHERE action='diabetes_case_viewed'").fetchall()
    check("opening it is in the Audit Log", [r[0] for r in seen], ["dee"])
    check("an administrator sees it too", ada.get(f"{V2}/diabetes/cases/{ref}").status_code, 200)

    me = dee.get(V2 + "/auth/me").json()
    check("an account says its programmes", me["programmes"], ["diabetes"])
    dee_id = me["id"]
    res = ada.patch(f"{V2}/staff/{dee_id}", json={"programmes": ["paediatrics", "diabetes"]})
    check("an administrator changes them", res.json()["programmes"], ["paediatrics", "diabetes"])
    res = dee.patch(f"{V2}/staff/{dee_id}", json={"programmes": ["diabetes"]})
    check("nobody changes their own", res.status_code in (400, 403), True)
    res = pam.post(V2 + "/registry/numbers/programmes", json={"phone": NEW, "programmes": []})
    check("a number keeps at least one programme", res.status_code, 400)
