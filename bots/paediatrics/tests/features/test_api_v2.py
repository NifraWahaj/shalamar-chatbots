"""The typed staff API the React pages use (src/shalamar/api_v2.py).

    uv run pytest tests/features/test_api_v2.py

Against a throwaway database: signing in, the same permissions as the older endpoints
(viewer, staff, a nurse's view-only post, an audit-reading post, administrator), the error
shapes the pages rely on, the staff accounts and patient registry actions, alerts, system
status and pause, the audit log and triage cases, how the React pages are
served, and that frontend/openapi.json matches the code.
"""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shalamar import accounts, api_v2, permissions

ROOT = Path(__file__).resolve().parents[4]  # the project folder
V2 = "/api/v2"
PASSWORD = "a long password 1"


@pytest.fixture
def client(staff_app):
    """A browser on the staff pages, signed in as `username` (or not at all)."""

    def make(username=None) -> TestClient:
        c = TestClient(staff_app)
        if username:
            res = c.post(V2 + "/auth/login", json={"username": username, "password": PASSWORD})
            assert res.status_code == 200, res.text
        return c

    return make


@pytest.mark.slow
def test_api_v2(check, client, staff_conv, staff_app, frontend_dist):
    store = staff_conv.store
    terminal = {"id": "", "username": "terminal", "name": "terminal"}
    for u, n, roles, job in [
        ("ada", "Ada Admin", ["doctor", "registration_officer", "system_admin"], "it_officer"),
        ("sam", "Sam Staff", ["doctor", "registration_officer"], "consultant"),
        ("lea", "Lea Lead", ["programme_lead"], "consultant"),
        ("vic", "Vic Viewer", ["viewer"], ""),
        ("nur", "Fay Front Desk", ["registration_officer"], "registration_officer"),
        ("hod", "Hamid Head", ["viewer"], "hod"),
    ]:
        assert accounts.create(store, terminal, u, n, roles, PASSWORD, job_title=job, works_in=["paediatrics"]).get(
            "ok"
        ), u

    # ---- signed out, and malformed requests --------------------------------------------------
    anon = client()
    res = anon.get(V2 + "/auth/me")
    check(
        "signed out: refused with a sentence to show",
        (res.status_code, res.json()),
        (401, {"error": "Please sign in again."}),
    )
    check("responses are never cached", res.headers.get("cache-control"), "no-store")
    res = anon.post(
        V2 + "/auth/login",
        content=json.dumps({"username": "ada", "password": PASSWORD}),
        headers={"Content-Type": "text/plain"},
    )
    check("a body that is not JSON is refused (no cross-site forms)", res.status_code, 415)
    res = anon.post(V2 + "/auth/login", json={"username": "ada"})
    check(
        "a missing field is a 422 with one sentence",
        (res.status_code, res.json()["error"]),
        (422, "password: Field required"),
    )
    res = anon.post(V2 + "/auth/login", json={"username": "ada", "password": PASSWORD, "admin": True})
    check("an unknown field is refused, not ignored", res.status_code, 422)
    res = anon.post(V2 + "/auth/login", json={"username": "ada", "password": "wrong"})
    check(
        "a wrong password gives the one vague message",
        (res.status_code, res.json()),
        (401, {"error": "Wrong username or password."}),
    )

    # ---- signing in: the cookie and what the account may do -------------------------------------
    res = anon.post(V2 + "/auth/login", json={"username": "vic", "password": PASSWORD})
    flags = res.headers.get("set-cookie", "")
    check(
        "signing in sets an HttpOnly, SameSite=Strict session cookie",
        ("sid=" in flags, "HttpOnly" in flags, "SameSite=Strict" in flags),
        (True, True, True),
    )
    check("and never shows a password hash", "pbkdf2" in res.text, False)
    caps = {u: client(u).get(V2 + "/auth/me").json() for u in ("ada", "sam", "vic", "nur", "hod")}
    check(
        "a viewer reads cases and does nothing else (but Help)",
        {k for k, v in caps["vic"]["capabilities"].items() if v},
        {"view_cases", "view_training"},
    )
    check(
        "every permission is reported, true or false",
        set(caps["vic"]["capabilities"]),
        set(permissions.PERMISSIONS),
    )
    check(
        "a doctor with the front desk role acts and uses the registry, but does not manage staff",
        {k: caps["sam"]["capabilities"][k] for k in ("act_on_cases", "use_registry", "manage_staff")},
        {"act_on_cases": True, "use_registry": True, "manage_staff": False},
    )
    check(
        "the front desk has the registry and nothing else (but Help)",
        {k for k, v in caps["nur"]["capabilities"].items() if v},
        {"use_registry", "correct_number", "view_training"},
    )
    check("a Head of Department (Viewer) does not read the Audit Log", caps["hod"]["capabilities"]["read_audit"], False)
    check(
        "only system administrators pause the chatbot",
        {u for u, c in caps.items() if c["capabilities"]["pause_chatbot"]},
        {"ada"},
    )
    check(
        "the roles and job title are described",
        (caps["sam"]["roles"], caps["sam"]["role_titles"], caps["sam"]["job_title_short"], caps["sam"]["department"]),
        (["doctor", "registration_officer"], ["Doctor", "Registration Officer"], "Consultant", "Paediatrics"),
    )

    ada, sam, vic, nur = client("ada"), client("sam"), client("vic"), client("nur")
    check("a viewer cannot open the registry", vic.post(V2 + "/registry/find", json={}).status_code, 403)
    check("the front desk cannot open cases", nur.get(V2 + "/cases").status_code, 403)
    check("staff cannot list staff accounts", sam.get(V2 + "/staff").status_code, 403)
    check("a viewer gets no alerts", vic.get(V2 + "/alerts").status_code, 403)

    # ---- staff accounts ----------------------------------------------------------------------
    omar = {
        "username": "omar",
        "name": "Omar Officer",
        "roles": ["doctor"],
        "password": PASSWORD,
        "job_title": "medical_officer",
    }
    res = ada.post(V2 + "/staff", json=omar)
    check(
        "no programme is given by default: one must be chosen",
        (res.status_code, res.json().get("error")),
        (400, "Choose at least one programme."),
    )
    res = ada.post(V2 + "/staff", json={**omar, "programmes": ["paediatrics"]})
    check("an administrator adds a staff member (201)", (res.status_code, res.json()["job_title_short"]), (201, "MO"))
    omar = res.json()["id"]
    res = ada.post(V2 + "/staff", json={"username": "omar", "name": "O", "roles": ["doctor"], "password": PASSWORD})
    check(
        "a taken username is a 400 with the reason",
        (res.status_code, res.json()),
        (400, {"error": "This username is already in use."}),
    )
    res = ada.post(V2 + "/staff", json={"username": "x1", "name": "X", "roles": ["doctor"], "password": "short"})
    check("a short password is refused by the same rule as before", res.json()["error"], "Use at least 10 characters.")
    res = ada.patch(V2 + f"/staff/{omar}", json={"active": False})
    check("an account is deactivated", (res.status_code, res.json()["active"]), (200, False))
    check("an unknown account is a 404", ada.patch(V2 + "/staff/nope", json={"active": True}).status_code, 404)
    me = caps["ada"]["id"]
    res = ada.patch(V2 + f"/staff/{me}", json={"roles": ["viewer"]})
    check(
        "nobody changes their own roles (separation of duties)",
        (res.status_code, res.json()["error"]),
        (400, "You cannot change your own roles or programmes, or deactivate your own account."),
    )
    res = ada.patch(V2 + f"/staff/{omar}", json={"roles": ["doctor", "viewer"]})
    check(
        "another administrator can, and someone can hold two roles",
        (res.status_code, res.json()["roles"]),
        (200, ["doctor", "viewer"]),
    )
    options = ada.get(V2 + "/staff/options").json()
    check(
        "Staff Accounts offers the roles and the job titles",
        ([r["id"] for r in options["roles"]], len(options["job_titles"])),
        (["system_admin", "programme_lead", "doctor", "registration_officer", "viewer"], 8),
    )
    listed = ada.get(V2 + "/staff").json()
    check("the list never shows a password hash", "pbkdf2" in json.dumps(listed), False)

    # ---- the patient registry ----------------------------------------------------------------
    family = {
        "numbers": [{"phone": "0300 1112223", "relation": "Mother"}, {"phone": "0301 4445556", "relation": "Father"}],
        "children": [{"name": "Hina Khan", "dob": "2024-02-01", "mr": "MR-901"}],
    }
    res = sam.post(V2 + "/registry/families", json=family)
    check(
        "nothing is stored before the parent has agreed",
        (res.status_code, res.json()["error"], store.enrolment("923001112223")),
        (400, "Tick that the parent has agreed before registering the family.", None),
    )
    family["parent_agreed"] = True
    res = sam.post(V2 + "/registry/families", json=family)
    check(
        "a second number is refused: one parent, one number",
        (res.status_code, res.json()["error"]),
        (400, "A family has one number: the parent who uses the chatbot."),
    )
    family["numbers"] = family["numbers"][:1]
    res = sam.post(V2 + "/registry/families", json=family)
    out = res.json()
    check(
        "staff register a family (201), with one code",
        (res.status_code, [len(c["code"]) for c in out["codes"]]),
        (201, [6]),
    )
    check(
        "the agreement is in the audit log, with who ticked it",
        store.db.execute(
            "SELECT detail FROM audit WHERE action='parent_agreed_at_registration' AND family=?",
            (store.family_of("phone", "923001112223"),),
        ).fetchone()[0],
        "by sam",
    )
    check("the code is not stored as itself", out["code"] in json.dumps(store.enrolment("923001112223")), False)
    res = sam.post(
        V2 + "/registry/families",
        json={
            "numbers": [{"phone": "0302 7778889"}],
            "parent_agreed": True,
            "children": [{"name": "Heena Khan", "dob": "2024-02-01"}],
        },
    )
    check(
        "a child who may already be registered is a 409 to confirm",
        (res.status_code, res.json()["needs_confirm"], res.json()["duplicate"][0]["name"]),
        (409, True, "Hina Khan"),
    )
    res = sam.post(
        V2 + "/registry/families",
        json={
            "numbers": [{"phone": "0302 7778889"}],
            "confirm_duplicate": True,
            "parent_agreed": True,
            "children": [{"name": "Heena Khan", "dob": "2024-02-01"}],
        },
    )
    check("and registered when staff confirm", res.status_code, 201)
    res = sam.post(V2 + "/registry/families", json={"numbers": [], "children": []})
    check("at least one number is required", res.status_code, 422)

    one = {"phone": "923001112223"}
    hina = sam.post(V2 + "/registry/children/family", json=one).json()
    check(
        "with the number waiting for its code",
        [(n["relation"], n["state"]) for n in hina["numbers"]],
        [("Mother", "awaiting_otp")],
    )
    res = sam.post(V2 + "/registry/numbers", json={"family": "923001112223", "phone": "0303 1231234"})
    check("there is no adding a number to a family", res.status_code in (404, 405), True)
    res = sam.post(V2 + "/registry/numbers/code", json={"phone": "923001112223"})
    check("there is no family code to issue", res.status_code in (404, 405), True)
    kid = hina["children"][0]["id"]
    res = sam.post(V2 + f"/registry/children/{kid}/code", json={"family": "923001112223"})
    check("a child's new code is issued", (res.status_code, len(res.json()["code"])), (200, 6))
    check(
        "access is switched off",
        sam.post(V2 + "/registry/numbers/access", json={"phone": "923001112223", "on": False}).status_code,
        200,
    )
    check(
        "an unknown number is refused",
        sam.post(V2 + f"/registry/children/{kid}/code", json={"family": "0399 0000000"}).status_code,
        400,
    )

    res = sam.post(
        V2 + "/registry/children", json={"family": "923001112223", "child": {"name": "Ali Khan", "dob": "2025-01-10"}}
    )
    check("a child is added (201)", res.status_code, 201)
    ali = sam.post(V2 + "/registry/children/family", json=one).json()["children"]
    ali = next(k for k in ali if k["name"] == "Ali Khan")
    res = sam.patch(
        V2 + f"/registry/children/{ali['id']}",
        json={"family": "923001112223", "child": {"name": "Ali Khan", "dob": "2025-01-10", "mr": "MR-950"}},
    )
    check("and corrected", res.status_code, 200)
    res = sam.post(
        V2 + "/registry/children", json={"family": "923001112223", "child": {"name": "Baby", "dob": "2099-01-01"}}
    )
    check("a future date of birth is refused", ("future" in res.json().get("error", ""), res.status_code), (True, 400))

    check("there are no requests from families to approve", sam.get(V2 + "/registry/requests").status_code, 404)

    check(
        "staff cannot remove a family",
        sam.post(V2 + "/registry/families/remove", json={"phone": "923027778889"}).status_code,
        403,
    )
    res = ada.post(V2 + "/registry/families/remove", json={"phone": "923027778889"})
    check("an administrator can, and is told what went", (res.status_code, res.json()["numbers"]), (200, 1))

    # ---- alerts ------------------------------------------------------------------------------
    store.add_alert("emergency", "Emergency result: Hina", sender_id="923001112223", programme="paediatrics")
    al = sam.get(V2 + "/alerts").json()
    check("staff see the alert", [a["kind"] for a in al["alerts"]], ["emergency"])
    sam.post(V2 + "/alerts/seen", json={})
    check(
        "an alert shows the family by its last four digits only",
        (
            "923001112223" in json.dumps(al),
            all(not a["family"] or a["family"].startswith("•••") for a in al["alerts"]),
        ),
        (False, True),
    )
    store.add_alert("quiet", "A family went quiet", sender_id="923001112223", programme="paediatrics")
    check("a new alert is unseen", sam.get(V2 + "/alerts").json()["unseen"], 1)
    check("alerts are marked seen", sam.post(V2 + "/alerts/seen", json={}).status_code, 200)
    check("and none are left unseen", sam.get(V2 + "/alerts").json()["unseen"], 0)

    # ---- system status and the pause for everyone ---------------------------------------------
    st = vic.get(V2 + "/system/status").json()
    check(
        "everyone sees whether it works and whether it is paused, but not each check",
        (st["state"] in ("ok", "fail"), st["health"], st["pause"]["paused"]),
        (True, None, None),
    )
    st = ada.get(V2 + "/system/status").json()
    check(
        "an administrator sees every check, and the reasons to pause",
        (len(st["health"]["items"]) > 0, [r["id"] for r in st["pause"]["reasons"] if r["needs_note"]]),
        (True, ["other"]),
    )
    check(
        "staff cannot pause the chatbot",
        sam.post(V2 + "/system/pause", json={"reason": "maintenance"}).status_code,
        403,
    )
    res = ada.post(V2 + "/system/pause", json={"reason": "nope"})
    check("a reason must be chosen", (res.status_code, res.json()["error"]), (400, "Choose a reason."))
    res = ada.post(V2 + "/system/pause", json={"reason": "other"})
    check(
        "Other needs a note",
        (res.status_code, res.json()["error"]),
        (400, "Enter the reason for pausing."),
    )
    res = ada.post(V2 + "/system/pause", json={"reason": "other", "note": "Shalamar asked us to"})
    check(
        "an administrator pauses it, with the reason and note",
        (res.status_code, res.json()["paused"]["by"], res.json()["paused"]["note"]),
        (200, "Ada Admin", "Shalamar asked us to"),
    )
    st = vic.get(V2 + "/system/status").json()
    check(
        "everyone sees it is paused, by whom and why",
        (st["state"], st["pause"]["paused"]["reason_label"], st["pause"]["paused"]["note"]),
        ("fail", "Other", "Shalamar asked us to"),
    )
    check("pausing twice is refused", ada.post(V2 + "/system/pause", json={"reason": "maintenance"}).status_code, 400)
    res = ada.delete(V2 + "/system/pause")
    check("and resumes it (no body needed)", (res.status_code, res.json()["told"]), (200, 0))
    check(
        "only administrators mark failed deliveries handled (staff get them as alerts)",
        sam.post(V2 + "/system/delivery-handled", json={}).status_code,
        403,
    )
    res = ada.post(V2 + "/system/delivery-handled", json={})
    check("and get fresh checks", (res.status_code, "items" in res.json()), (200, True))

    # ---- a conversation, as a test family on the web channel ---------------------------------
    family_phone = "923000000101"
    staff_conv.greeting("web", family_phone)
    staff_conv.handle("web", family_phone, "yes")
    staff_conv.handle("web", family_phone, "he has a cough")

    # ---- triage cases ---------------------------------------------------------------------------
    listed = vic.get(V2 + "/cases").json()
    case_id = listed[0]["id"]
    check(
        "the conversation is a case, shown by its last four digits only",
        (listed[0]["who"].startswith("•••"), family_phone in json.dumps(listed)),
        (True, False),
    )

    def viewed():
        return store.db.execute("SELECT COUNT(*) FROM audit WHERE action='case_viewed'").fetchone()[0]

    before = viewed()
    detail = vic.get(V2 + f"/cases/{case_id}").json()
    check(
        "a case has its path, conversation and story",
        (len(detail["steps"]) > 0, len(detail["chat"]) > 0, "headline" in detail["story"]),
        (True, True, True),
    )
    check("reading a case is recorded by the server, with who read it", viewed(), before + 1)
    vic.get(V2 + f"/cases/{case_id}")
    vic.post(V2 + f"/cases/{case_id}/views", json={})
    check("the page refreshing it, or opening it again, is not recorded twice", viewed(), before + 1)
    check("an unknown case is a 404", vic.get(V2 + "/cases/nope").status_code, 404)
    check(
        "a viewer cannot stop the chatbot, even for a case that does not exist",
        (
            vic.post(V2 + f"/cases/{case_id}/stop", json={}).status_code,
            vic.post(V2 + "/cases/nope/stop", json={}).status_code,
        ),
        (403, 403),
    )
    msgs = vic.get(V2 + "/staff-messages", params={"programme": "paediatrics"}).json()
    res = sam.post(V2 + f"/cases/{case_id}/stop", json={"message": msgs[0]["id"]})
    check(
        "staff stop the chatbot for a family, with an agreed message",
        (res.status_code, bool(res.json()["sent"])),
        (200, True),
    )
    check(
        "the case shows it stopped",
        bool(next(c for c in vic.get(V2 + "/cases").json() if c["id"] == case_id)["stopped_at"]),
        True,
    )
    check(
        "the staff message is queued for the family",
        len(store.take_outbox("web", family_phone)) >= 1,
        True,
    )
    check("and resume it", sam.post(V2 + f"/cases/{case_id}/resume", json={}).status_code, 200)
    res = sam.post(V2 + f"/cases/{case_id}/checkin-now", json={})
    check(
        "no check-in waiting: said plainly",
        (res.status_code, res.json()["error"]),
        (400, "No check-in is waiting for this conversation."),
    )
    res = sam.post(V2 + f"/cases/{case_id}/assignment/take", json={})
    check(
        "a doctor takes the case",
        (res.status_code, res.json()["assignment"]["assignee_name"]),
        (200, "Sam Staff (Consultant)"),
    )
    check(
        "a viewer sees who has it, and may do nothing about it",
        vic.get(V2 + f"/cases/{case_id}/assignment").json()["can"],
        {"take": False, "review": False},
    )
    med = sam.get(V2 + f"/cases/{case_id}/medicine").json()
    check(
        "a consultant may add medicine reminders; a viewer may not",
        (med["can_prescribe"], vic.get(V2 + f"/cases/{case_id}/medicine").json()["can_prescribe"]),
        (True, False),
    )
    tomorrow = (datetime.now(UTC) + timedelta(hours=5, days=1)).date().isoformat()
    course = {"medicine": "Amoxicillin syrup", "dose": "5 ml", "per_day": 4, "times": med["default_times"]["4"],
              "days": 3, "start_date": tomorrow, "reminder": "dose"}  # fmt: skip
    res = sam.post(V2 + f"/cases/{case_id}/medicine", json={"course": course})
    check("a medicine given 4 times a day", (res.status_code, [c["times"] for c in res.json()["courses"]]),
          (201, [["08:00", "12:00", "16:00", "20:00"]]))  # fmt: skip
    chart = vic.get(V2 + "/flowchart").json()
    check(
        "the IMNCI chart and the guideline help are there",
        (len(chart["nodes"]) > 20, len(vic.get(V2 + "/guideline-help").json()) > 20),
        (True, True),
    )

    # ---- the audit log ---------------------------------------------------------------------------
    hod = client("hod")
    page = ada.get(V2 + "/audit").json()
    check(
        "a system administrator reads the audit log; doctors and viewers do not",
        (len(page["entries"]) > 0, sam.get(V2 + "/audit").status_code, hod.get(V2 + "/audit").status_code),
        (True, 403, 403),
    )
    check(
        "each entry comes with its plain name, kind and mark",
        set(page["entries"][0]) >= {"label", "category", "severity", "who", "detail"},
        True,
    )
    check(
        "the tabs count what the other filters leave",
        page["counts"]["all"],
        page["counts"]["staff"] + page["counts"]["other"],
    )
    signins = ada.get(V2 + "/audit", params={"category": "signin"}).json()["entries"]
    check("filtered by kind", (len(signins) > 0, {e["category"] for e in signins}), (True, {"signin"}))
    check(
        "and searched",
        all(
            "Sam" in e["who"] or "sam" in e["detail"].lower() or "Sam" in e["detail"]
            for e in ada.get(V2 + "/audit", params={"q": "sam staff"}).json()["entries"]
        ),
        True,
    )
    check("the chain of entries is intact", ada.get(V2 + "/audit/verify").json()["ok"], True)
    check("viewers cannot export it", hod.get(V2 + "/audit/export.csv").status_code, 403)
    res = ada.get(V2 + "/audit/export.csv", params={"category": "signin"})
    check(
        "as a CSV of what the page shows, and recorded",
        (
            res.headers.get("content-type"),
            res.text.lstrip("\ufeff").splitlines()[0],
            ada.get(V2 + "/audit", params={"q": "Audit Log exported"}).json()["counts"]["all"] >= 1,
        ),
        (
            "text/csv; charset=utf-8",
            '"When","Who","What","Patient","Case","Family","Family reference","Details","Entry"',
            True,
        ),
    )

    check(
        "viewers cannot export the de-identified case data",
        hod.get(V2 + "/programmes/paediatrics/study.csv").status_code,
        403,
    )
    check("nor administrators", ada.get(V2 + "/programmes/paediatrics/study.csv").status_code, 403)
    res = client("lea").get(V2 + "/programmes/paediatrics/study.csv")
    head = res.text.lstrip("\ufeff").splitlines()[0].split(",")
    check(
        "the de-identified case data: one row per check, study codes, no names or numbers, and recorded",
        (
            res.headers.get("content-type"),
            head[:3],
            any(w in head for w in ("label", "name", "phone", "mr_number", "dob", "parent_words")),
            ada.get(V2 + "/audit", params={"q": "Case data exported"}).json()["counts"]["all"] >= 1,
        ),
        ("text/csv; charset=utf-8", ["study_code", "check_number", "age_months"], False, True),
    )

    # ---- the React pages ----------------------------------------------------------------------
    res = anon.get("/login")
    check(
        "the sign-in page is the React app, with a content security policy",
        (
            res.status_code,
            "id=root" in res.text,
            "script-src 'self'" in res.headers.get("content-security-policy", ""),
            res.headers.get("x-frame-options"),
            res.headers.get("cache-control"),
        ),
        (200, True, True, "DENY", "no-store"),
    )
    res = client().get("/families", follow_redirects=False)
    check(
        "signed out, a React page sends you to sign in and back",
        (res.status_code, res.headers.get("location")),
        (302, "/login?next=/families"),
    )
    check(
        "the server checks the page's level before sending the app",
        (
            vic.get("/families").status_code,
            sam.get("/staff").status_code,
            sam.get("/families").status_code,
            ada.get("/staff").status_code,
            vic.get("/admin").status_code,
            vic.get("/audit").status_code,
            ada.get("/audit").status_code,
        ),
        (403, 403, 200, 200, 200, 403, 200),
    )
    res = anon.get("/ui/assets/index-abc123.js")
    check(
        "the app's files are kept by the browser for good (their names change with them)",
        (res.status_code, res.headers.get("cache-control"), res.headers.get("content-type", "")[:15]),
        (200, "public, max-age=31536000, immutable", "text/javascript"),
    )
    check(
        "nothing outside the build's assets folder can be reached",
        [
            anon.get(u).status_code
            for u in (
                "/ui/assets/../index.html",
                "/ui/assets/%2e%2e/%2e%2e/secret.txt",
                "/ui/assets/missing.js",
                "/ui/index.html",
            )
        ],
        [404, 404, 404, 404],
    )
    staff_app.state.frontend_dist = frontend_dist.parent / "not-built"
    res = anon.get("/login")
    staff_app.state.frontend_dist = frontend_dist
    check("an unbuilt front end says how to build it", (res.status_code, "npm run build" in res.text), (503, True))

    # ---- signing out, and the contract ---------------------------------------------------------
    check(
        "signing out ends the session",
        (vic.post(V2 + "/auth/logout", json={}).status_code, vic.get(V2 + "/auth/me").status_code),
        (200, 401),
    )
    in_urls = [rt.path for rt in api_v2.router.routes if "phone" in rt.path or "family}" in rt.path]
    check("no phone number is ever part of a URL", in_urls, [])
    run = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "export_openapi.py"), "--check"], capture_output=True, text=True
    )
    check("frontend/openapi.json matches the code", run.returncode, 0)
