"""Roles and permissions: administrators change what each role can do, safely.

    uv run pytest tests/features/test_access_page.py

The live set is the agreed file until an administrator saves a change; each save is a new
version, with a note, in the Audit Log, and takes effect at once. A change is previewed first:
who gains or loses what. It cannot lock the editor or everyone out, or remove a role someone
holds. Reset brings back the agreed set.
"""

import copy

import pytest
from fastapi.testclient import TestClient
from helpers import staff_server

from shalamar import accounts, permissions

V2 = "/api/v2"
PASSWORD = "a long password 1"


@pytest.fixture
def client(staff_app):
    def make(username: str) -> TestClient:
        c = TestClient(staff_app)
        res = c.post(V2 + "/auth/login", json={"username": username, "password": PASSWORD})
        assert res.status_code == 200, res.text
        return c

    return make


def test_roles_and_permissions(check, client, staff_conv, frontend_dist):
    store = staff_conv.store
    terminal = {"id": "", "username": "terminal", "name": "terminal"}
    for u, n, roles, job in [
        ("ada", "Ada Admin", ["system_admin"], "it_officer"),
        ("sam", "Sam Consultant", ["doctor"], "consultant"),
        ("fay", "Fay Front Desk", ["registration_officer"], "registration_officer"),
    ]:
        assert accounts.create(store, terminal, u, n, roles, PASSWORD, job_title=job, works_in=["paediatrics"]).get(
            "ok"
        ), u
    ada, sam, fay = client("ada"), client("sam"), client("fay")

    # ---- who may use it ----------------------------------------------------------------------
    check("a doctor cannot open it", sam.get(V2 + "/access").status_code, 403)
    check("nor change it", sam.put(V2 + "/access", json={"policy": {}}).status_code, 403)
    view = ada.get(V2 + "/access").json()
    check("until a change is saved, the agreed set is in use", (view["source"], view["version"]), ("agreed", 0))
    check("it says how many hold each role", (view["held"]["doctor"], view["held"]["registration_officer"]), (1, 1))
    check("today the front desk cannot open cases", fay.get(V2 + "/cases").status_code, 403)

    # ---- a change: the front desk may read cases ---------------------------------------------
    policy = copy.deepcopy(view["policy"])
    policy["roles"]["registration_officer"]["grants"].append("view_cases")
    pre = ada.post(V2 + "/access/preview", json={"policy": policy}).json()
    check("the preview finds nothing in the way", (pre["valid"], pre["problems"]), (True, []))
    check(
        "and says exactly who gains what, and how many accounts",
        [(c["who"], c["gains"], c["loses"], c["accounts"]) for c in pre["changes"]],
        [("Registration Officer", ["view_cases"], [], 1)],
    )
    res = ada.put(V2 + "/access", json={"policy": policy})
    check("a change needs a note", (res.status_code, res.json()["error"]), (400, "Enter a reason for this change."))
    res = ada.put(V2 + "/access", json={"policy": policy, "note": "Front desk reads cases"})
    check("saved, as version 1", (res.status_code, res.json()["version"], res.json()["source"]), (200, 1, "saved"))
    check("it takes effect at once", fay.get(V2 + "/cases").status_code, 200)
    entry = store.audit_between(None, None, 1)[0]
    check(
        "the Audit Log has who, why and what changed",
        (entry["action"], "Front desk reads cases" in entry["detail"], "gains View Cases" in entry["detail"]),
        ("access_changed", True, True),
    )

    # ---- what cannot be saved --------------------------------------------------------------
    locked = copy.deepcopy(policy)
    locked["roles"]["system_admin"]["grants"].remove("manage_access")
    res = ada.put(V2 + "/access", json={"policy": locked, "note": "oops"})
    check(
        "an administrator cannot remove their own access to this page",
        (res.status_code, "lose access" in res.json()["error"]),
        (400, True),
    )
    check("naming the permission as the page does", "keep Manage Roles" in res.json()["error"], True)
    orphan = copy.deepcopy(policy)
    del orphan["roles"]["doctor"]
    orphan["job_titles"] = [j for j in orphan["job_titles"] if "doctor" not in j["roles"]]
    pre = ada.post(V2 + "/access/preview", json={"policy": orphan}).json()
    check(
        "a role someone holds cannot be removed",
        any("Sam Consultant holds the role" in p for p in pre["problems"]),
        True,
    )
    typo = copy.deepcopy(policy)
    typo["roles"]["doctor"]["grants"].append("prescribe_everything")
    pre = ada.post(V2 + "/access/preview", json={"policy": typo}).json()
    check(
        "a permission that does not exist is refused",
        (pre["valid"], "prescribe_everything" in " ".join(pre["problems"])),
        (False, True),
    )
    check("nothing refused was saved", ada.get(V2 + "/access").json()["version"], 1)

    # ---- after a restart, history, and back to the agreed set ---------------------------------
    permissions.unbind()
    staff_server(staff_conv, frontend_dist=frontend_dist)
    check(
        "a restarted server keeps the saved set",
        "view_cases" in permissions.policy().roles["registration_officer"].grants,
        True,
    )
    check("every version is kept, newest first", [h["version"] for h in ada.get(V2 + "/access/history").json()], [1])
    res = ada.post(V2 + "/access/reset", json={"note": ""})
    check("reset is saved as a new version", (res.status_code, res.json()["version"]), (200, 2))
    check("the front desk is back to the registry alone", fay.get(V2 + "/cases").status_code, 403)


def test_adding_a_role(check, client, staff_conv):
    store = staff_conv.store
    terminal = {"id": "", "username": "terminal", "name": "terminal"}
    assert accounts.create(
        store,
        terminal,
        "ada",
        "Ada Admin",
        ["system_admin"],
        PASSWORD,
        job_title="it_officer",
        works_in=["paediatrics"],
    )
    ada = client("ada")
    policy = copy.deepcopy(ada.get(V2 + "/access").json()["policy"])

    bad = copy.deepcopy(policy)
    bad["roles"]["Nurse Lead!"] = {"title": "Nurse lead", "description": "", "grants": []}
    check(
        "a role id is a plain lower-case name",
        ada.post(V2 + "/access/preview", json={"policy": bad}).json()["valid"],
        False,
    )
    blank = copy.deepcopy(policy)
    blank["roles"]["nurse_lead"] = {"title": " ", "description": "", "grants": []}
    check("a role needs a name", ada.post(V2 + "/access/preview", json={"policy": blank}).json()["valid"], False)

    policy["roles"]["nurse_lead"] = {"title": "Nurse lead", "description": "Runs the ward.", "grants": ["view_cases"]}
    pre = ada.post(V2 + "/access/preview", json={"policy": policy}).json()
    check(
        "the preview shows the new role and what it can do",
        [(c["who"], c["status"], c["gains"]) for c in pre["changes"]],
        [("Nurse lead", "added", ["view_cases"])],
    )
    res = ada.put(V2 + "/access", json={"policy": policy, "note": "A role for the ward lead"})
    check("saved with a note", res.status_code, 200)
    check("in the Audit Log", "Nurse lead: added" in store.audit_between(None, None, 1)[0]["detail"], True)
    options = [r["id"] for r in ada.get(V2 + "/staff/options").json()["roles"]]
    check("and it can be given to accounts", "nurse_lead" in options, True)
