"""Staff sign-in, roles, and who may open each page and use each part of the staff API.

    uv run pytest tests/features/test_auth.py

Runs the real web server on a spare port against a throwaway database, and
checks that every page and action refuses anyone without the right role.
"""

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from shalamar import accounts, auth


class Client:
    def __init__(self, base):
        self.base, self.cookie = base, None

    def call(self, method, path, body=None, ctype="application/json"):
        req = urllib.request.Request(
            self.base + path, method=method, data=None if body is None else json.dumps(body).encode()
        )
        if body is not None:
            req.add_header("Content-Type", ctype)
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        opener = urllib.request.build_opener(NoRedirect)
        try:
            resp = opener.open(req, timeout=10)
        except urllib.error.HTTPError as e:
            resp = e
        set_cookie = resp.headers.get("Set-Cookie")
        if set_cookie:
            self.cookie = set_cookie.split(";")[0]
        raw = resp.read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw.decode(errors="ignore")
        return resp.status, data, resp.headers


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


@pytest.mark.slow
def test_auth(check, staff_conv, live_server):
    store = staff_conv.store

    # ---- passwords and accounts, directly ------------------------------
    h = auth.hash_password("correct horse battery")
    check("a password is not stored as itself", "correct horse" in h, False)
    check("the right password matches", auth.check_password("correct horse battery", h), True)
    check("a wrong one does not", auth.check_password("wrong", h), False)
    terminal = {"id": "", "username": "terminal", "name": "terminal"}
    check(
        "a short password is refused",
        "error" in accounts.create(store, terminal, "x", "X", ["system_admin"], "short", works_in=["paediatrics"]),
        True,
    )
    for u, n, roles in [
        ("ada", "Ada Admin", ["doctor", "front_desk", "system_admin"]),
        ("sam", "Sam Staff", ["doctor", "front_desk"]),
        ("vic", "Vic Viewer", ["viewer"]),
    ]:
        accounts.create(store, terminal, u, n, roles, "a long password 1", works_in=["paediatrics"])
    check(
        "a duplicate username is refused",
        "error"
        in accounts.create(
            store, terminal, "ada", "A", ["system_admin"], "a long password 1", works_in=["paediatrics"]
        ),
        True,
    )

    # ---- the server -----------------------------------------------------
    base = live_server

    V2 = "/api/v2"

    def login(c, u, pw="a long password 1"):
        return c.call("POST", V2 + "/auth/login", {"username": u, "password": pw})

    anon = Client(base)
    st, _, hd = anon.call("GET", "/admin")
    check("signed out: a page sends you to sign in", (st, hd.get("Location", "")[:6]), (302, "/login"))
    st, _, hd = anon.call("GET", "/")
    check("the portal's own address opens on Triage Cases", (st, hd.get("Location")), (302, "/admin"))
    check("signed out: the API refuses", anon.call("GET", V2 + "/cases")[0], 401)
    check("signed out: a case's existence is not revealed", anon.call("GET", V2 + "/cases/nope")[0], 401)
    check("the sign-in page itself is open", anon.call("GET", "/login")[0], 200)
    check(
        "a non-JSON post is refused (no cross-site forms)",
        anon.call("POST", V2 + "/auth/login", {"a": 1}, ctype="text/plain")[0],
        415,
    )
    check("the older API is gone", anon.call("POST", "/api/login", {"username": "vic", "password": "x"})[0], 405)

    st, out, _ = login(anon, "vic", "nope")
    check("a wrong password gives one vague message", (st, out.get("error")), (401, "Wrong username or password."))
    st, out, _ = login(anon, "nobody", "nope")
    check("an unknown username gives the same message", out.get("error"), "Wrong username or password.")

    vic = Client(base)
    st, _, hd = login(vic, "vic")
    check("a viewer can sign in", st, 200)
    flags = hd.get("Set-Cookie", "")
    check(
        "the session cookie is HttpOnly and SameSite=Strict",
        "HttpOnly" in flags and "SameSite=Strict" in flags,
        True,
    )
    check(
        "the session token is not stored as itself",
        vic.cookie.split("=", 1)[1]
        in json.dumps([dict(x) for x in store.db.execute("SELECT * FROM session").fetchall()]),
        False,
    )
    check("a viewer can read conversations", vic.call("GET", V2 + "/cases")[0], 200)
    check("a viewer cannot stop the assistant", vic.call("POST", V2 + "/cases/x/stop", {})[0], 403)
    check("a viewer cannot register families", vic.call("GET", V2 + "/registry/families")[0], 403)
    check("a viewer cannot open the Families page", vic.call("GET", "/families")[0], 403)

    sam = Client(base)
    login(sam, "sam")
    st, out, _ = sam.call(
        "POST",
        V2 + "/registry/families",
        {
            "numbers": [{"phone": "0300 1112223"}],
            "parent_agreed": True,
            "children": [{"name": "Hina", "dob": "2024-02-01", "mr": "MR-901"}],
        },
    )
    check("staff can register a family", st, 201)
    check("and get a six-digit code once", len(out.get("code", "")), 6)

    def families(c):
        return c.call("GET", V2 + "/registry/families")[1]

    fam = next(f for f in families(sam) if f["phone"] == "923001112223")
    check("the family is listed, waiting for its code", fam["state"], "awaiting_otp")
    check("with the child on record", [c["name"] for c in fam["children"]], ["Hina"])
    check("the code is not stored as itself", out["code"] in json.dumps(store.enrolment("923001112223")), False)
    check(
        "registering the same number twice is refused",
        sam.call(
            "POST",
            V2 + "/registry/families",
            {
                "numbers": [{"phone": "03001112223"}],
                "parent_agreed": True,
                "children": [{"name": "A", "dob": "2024-01-01"}],
            },
        )[0],
        400,
    )
    check(
        "a future date of birth is refused",
        "future"
        in sam.call(
            "POST",
            V2 + "/registry/families",
            {
                "numbers": [{"phone": "03009998887"}],
                "parent_agreed": True,
                "children": [{"name": "A", "dob": "2099-01-01"}],
            },
        )[1].get("error", ""),
        True,
    )
    check(
        "staff can switch access off",
        sam.call("POST", V2 + "/registry/numbers/access", {"phone": "923001112223", "on": False})[0],
        200,
    )
    hina = next(f for f in sam.call("GET", V2 + "/registry/families")[1] if f["phone"] == "923001112223")
    check(
        "staff can issue a child a new code",
        len(
            sam.call("POST", V2 + f"/registry/children/{hina['children'][0]['id']}/code", {"family": "923001112223"})[
                1
            ].get("code", "")
        ),
        6,
    )
    check("staff cannot manage staff", sam.call("GET", V2 + "/staff")[0], 403)
    check("staff cannot open the Staff page", sam.call("GET", "/staff")[0], 403)
    check("staff cannot open the Audit Log", sam.call("GET", "/audit")[0], 403)
    kid = next(f for f in families(sam) if f["phone"] == "923001112223")["children"][0]
    check(
        "staff can correct a child's name",
        sam.call(
            "PATCH",
            V2 + f"/registry/children/{kid['id']}",
            {"family": "923001112223", "child": {"name": "Aliya", "dob": kid["dob"], "mr": kid["mr"]}},
        )[0],
        200,
    )
    fam = next(f for f in families(sam) if f["phone"] == "923001112223")
    check("the corrected name is kept", fam["children"][0]["name"], "Aliya")
    check(
        "a child from another family cannot be edited",
        "not in this family"
        in sam.call(
            "PATCH",
            V2 + "/registry/children/nope",
            {"family": "923001112223", "child": {"name": "X", "dob": "2024-01-01"}},
        )[1].get("error", ""),
        True,
    )
    check(
        "staff cannot remove a family",
        sam.call("POST", V2 + "/registry/families/remove", {"phone": "923001112223"})[0],
        403,
    )
    check("staff cannot read the audit trail", sam.call("GET", V2 + "/audit")[0], 403)
    check("staff can see system status", sam.call("GET", V2 + "/system/status")[0], 200)
    audit = " ".join(
        a["detail"] for a in store.db.execute("SELECT detail FROM audit WHERE action='enrolled'").fetchall()
    )
    check("the audit log names who registered it", "sam" in audit, True)

    ada = Client(base)
    login(ada, "ada")
    check("an admin can open the Staff page", ada.call("GET", "/staff")[0], 200)
    check("an admin can open the Audit Log", ada.call("GET", "/audit")[0], 200)
    check(
        "an admin can remove a family",
        ada.call("POST", V2 + "/registry/families/remove", {"phone": "923001112223"})[0],
        200,
    )
    check("the removed family is gone", any(f["phone"] == "923001112223" for f in families(ada)), False)
    check("a backup was taken first", any((Path(store.path).parent / "backups").glob("before-remove-2223-*.db")), True)
    trail = ada.call("GET", V2 + "/audit?tab=staff")[1]["entries"]
    check("the audit trail lists sign-ins", any(x["action"] == "login" for x in trail), True)
    vic_id = store.staff_by_username("vic")["id"]
    check("an admin can deactivate an account", ada.call("PATCH", V2 + f"/staff/{vic_id}", {"active": False})[0], 200)
    check("which signs them out straight away", vic.call("GET", V2 + "/cases")[0], 401)
    ada_id = store.staff_by_username("ada")["id"]
    check(
        "an admin cannot change their own roles",
        ada.call("PATCH", V2 + f"/staff/{ada_id}", {"roles": ["viewer"]})[0],
        400,
    )

    sam.call("POST", V2 + "/auth/logout", {})
    check("signing out ends the session", sam.call("GET", V2 + "/registry/families")[0], 401)

    # ---- lockout ----------------------------------------------------------
    for _ in range(auth.MAX_FAILURES):
        login(anon, "ada", "wrong")
    st, out, _ = login(anon, "ada")
    check("after repeated wrong passwords the account is locked", "Too many" in out.get("error", ""), True)

    check(
        "the guideline booklet needs a signed-in staff member",
        anon.call("GET", "/guideline/imnci-2019.pdf")[0],
        302,
    )
    reader = Client(base)
    login(reader, "sam")
    st, _, hd = reader.call("GET", "/guideline/imnci-2019.pdf")
    check("a signed-in viewer can open it", (st, hd.get("Content-Type")), (200, "application/pdf"))
