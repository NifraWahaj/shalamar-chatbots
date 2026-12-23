"""One staff portal for every chatbot on the shared number (src/shalamar/programmes.py, agreed
22 Dec 2026).

    uv run pytest tests/features/test_shared_portal.py

Case numbers per programme; lists with initials only; the case page with the full name and MR
number; each staff account sees only its programmes' cases and alerts; a number's programmes.
"""

import pytest
from fastapi.testclient import TestClient
from helpers import Chat, paediatric_calls

from shalamar import accounts, cases, programmes
from shalamar_paediatrics import registration

V2 = "/api/v2"
PASSWORD = "a long password 1"
DESK = {"id": "", "username": "desk", "name": "Desk"}
CH = "whatsapp"
FAMILY = "923007770002"


def _family(store, conv) -> None:
    """A paediatric family through its code, language and consent, with a check started."""
    out = registration.register(store, DESK, FAMILY, "", [{"name": "Zara Khan", "dob": "2024-01-01", "mr": "P-77"}])
    for said in (out["codes"][0]["code"], "English", "I agree", "yes", "cough"):
        Chat(conv).handle(CH, FAMILY, said)


def test_initials_and_initials_only(check):
    check("two names", programmes.initials("Zainab Ali"), "Z.A.")
    check("one name", programmes.initials("Sara"), "S.")
    check("no name", programmes.initials(None), "?")


def test_case_numbers_initials_and_who_sees_what(check, staff_conv):
    store, conv = staff_conv.store, staff_conv
    _family(store, conv)
    admin = {"roles": ["system_admin"], "programmes": ["paediatrics"]}
    rows = cases.case_rows(store, paediatric_calls(store), admin)
    ours = [r for r in rows if r["who"].endswith(FAMILY[-4:])]
    check("the family's case is listed", len(ours), 1)
    check("with its programme", ours[0]["programme"], "paediatrics")
    check("a paediatric case number", ours[0]["case_number"].startswith("P-"), True)
    check("initials, not the name", ours[0]["patient"], "Z.K.")
    check("no MR number in the list", any("MR-" in str(v) for r in rows for v in r.values()), False)
    again = cases.case_rows(store, paediatric_calls(store), admin)
    check("numbers never change", [r["case_number"] for r in again], [r["case_number"] for r in rows])
    numbers = [int(r["case_number"][2:]) for r in sorted(rows, key=lambda r: r["started_at"] or "")]
    check("numbered in the order the cases started", numbers, sorted(numbers))
    nobody = {"roles": ["doctor"], "programmes": ["another"]}
    check("staff of another programme see none of these", cases.case_rows(store, paediatric_calls(store), nobody), [])


def test_alerts_by_programme(check, staff_conv):
    store = staff_conv.store
    store.add_alert("test", "For paediatrics", programme="paediatrics", key="a1")
    store.add_alert("test", "For another programme", programme="another", key="a2")
    seen = [a["title"] for a in store.alerts(programmes={"paediatrics"}) if a["kind"] == "test"]
    check("paediatric staff see their programme's alerts only", seen, ["For paediatrics"])
    every = [a["title"] for a in store.alerts() if a["kind"] == "test"]
    check("administrators see every programme's", sorted(every), ["For another programme", "For paediatrics"])


@pytest.fixture
def client(staff_app):
    def make(username: str) -> TestClient:
        c = TestClient(staff_app)
        assert c.post(V2 + "/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c

    return make


def test_the_staff_api(check, client, staff_conv):
    store, conv = staff_conv.store, staff_conv
    _family(store, conv)
    for u, roles in [("ada", ["doctor", "front_desk", "system_admin"]), ("pam", ["doctor", "front_desk"])]:
        assert accounts.create(store, DESK, u, u.title(), roles, PASSWORD, works_in=["paediatrics"]).get("ok"), u
    pam, ada = client("pam"), client("ada")

    cases = [c for c in pam.get(V2 + "/cases").json() if c["who"].endswith(FAMILY[-4:])]
    check("the case, by case number and initials", (cases[0]["case_number"][:2], cases[0]["patient"]), ("P-", "Z.K."))
    page = pam.get(f"{V2}/cases/{cases[0]['id']}").json()
    check(
        "the case page has the full name and MR",
        (page["patient"]["name"], page["patient"]["mr"]),
        ("Zara Khan", "P-77"),
    )

    me = pam.get(V2 + "/auth/me").json()
    check("an account says its programmes", me["programmes"], ["paediatrics"])
    res = pam.patch(f"{V2}/staff/{me['id']}", json={"programmes": ["paediatrics"]})
    check("nobody changes their own", res.status_code in (400, 403), True)
    res = ada.patch(f"{V2}/staff/{me['id']}", json={"programmes": ["paediatrics"]})
    check("an administrator can", (res.status_code, res.json()["programmes"]), (200, ["paediatrics"]))
    res = pam.post(V2 + "/registry/numbers/programmes", json={"phone": FAMILY, "programmes": []})
    check("a number keeps at least one programme", res.status_code, 400)
    res = pam.post(V2 + "/registry/numbers/programmes", json={"phone": FAMILY, "programmes": ["paediatrics"]})
    check("and can be given its programmes", res.status_code, 200)
    families = {f["phone"]: f for f in registration.families(store)}
    check("the registry shows a number's programmes", families[FAMILY]["programmes"], ["paediatrics"])
