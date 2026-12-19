"""The FHIR endpoint Shalamar's system reads records from: /fhir.

    uv run pytest tests/features/test_fhir_api.py

Exporting a Bundle from the case page covers "another system could read this". Connecting to
an EMR means another system reading it by itself, overnight, with nobody clicking Export, and
that needs the records served over HTTP with discovery documents and a token in front of them
(Shalamar asked for SMART on FHIR).

What this file holds it to: a token is required and a key buys one; the scopes on the token
are enforced rather than decorative; the resources are the same ones the export produces, so
the two can never drift; a refusal is an OperationOutcome, because a FHIR client cannot read
our own error shape; nothing is cached; and every read is in the Audit Log under the name on
the key.
"""

import pytest
from fastapi.testclient import TestClient

from shalamar import api_key, fhir, fhir_api, registration

STAFF = {"name": "Nurse Test", "username": "nurse"}
PHONE = "923000005601"
MR = "MR-9001"


@pytest.fixture
def connected(staff_app, staff_conv):
    """Their system with a live key, a registered child, and one finished check to read."""
    store = staff_conv.store
    registration.register(store, STAFF, PHONE, MR, [{"name": "Hira", "dob": "2023-06-01", "mr": MR}])
    child = store.children(store.household_for("phone", PHONE))[0]
    assessment = store.start_assessment(child.id)
    store.record_fact(assessment.id, "fever", True, "asked")
    # Finished directly: this file is about the endpoint, not about how a check is run, and
    # only completed checks are served.
    store.db.execute(
        "UPDATE assessment SET state='complete', completed_at=?, colour='yellow', action='Come to the OPD.' WHERE id=?",
        ("2025-11-13T09:00:00+00:00", assessment.id),
    )
    store.db.commit()
    key, _ = api_key.make(store, "Shalamar IT", by="a test")
    return TestClient(staff_app), store, key, child, assessment.id


def token_for(client, key, scope=""):
    body = {"grant_type": "client_credentials"}
    if scope:
        body["scope"] = scope
    r = client.post("/fhir/token", data=body, headers={api_key.HEADER: key})
    return r


def bearer(client, key, scope=""):
    return {"Authorization": f"Bearer {token_for(client, key, scope).json()['access_token']}"}


def test_a_client_can_find_its_own_way_in(check, connected):
    """A FHIR client reads these two before anything else; without them a human has to be
    told the addresses by hand, which is how an integration rots."""
    client, *_ = connected

    smart = client.get("/fhir/.well-known/smart-configuration")
    check("the SMART document is public", smart.status_code, 200)
    check("it names the token endpoint", smart.json()["token_endpoint"].endswith("/fhir/token"), True)
    check("and the grant we support", smart.json()["grant_types_supported"], ["client_credentials"])
    check(
        "and says plainly that it is not the Backend Services profile",
        smart.json()["token_endpoint_auth_methods_supported"],
        ["client_secret_basic"],
    )

    cap = client.get("/fhir/metadata")
    check("the CapabilityStatement is public too", cap.status_code, 200)
    check("it is one", cap.json()["resourceType"], "CapabilityStatement")
    check("for R4", cap.json()["fhirVersion"], "4.0.1")
    check(
        "and lists what can be read",
        sorted(r["type"] for r in cap.json()["rest"][0]["resource"]),
        ["Encounter", "Patient"],
    )


def test_a_key_buys_a_token_and_nothing_else_does(check, connected):
    client, _store, key, _child, _aid = connected

    check("no key, no token", client.post("/fhir/token", data={"grant_type": "client_credentials"}).status_code, 401)
    check(
        "a wrong key, no token",
        client.post(
            "/fhir/token", data={"grant_type": "client_credentials"}, headers={api_key.HEADER: "shal_nonsense"}
        ).status_code,
        401,
    )
    check(
        "only client_credentials",
        client.post("/fhir/token", data={"grant_type": "password"}, headers={api_key.HEADER: key}).status_code,
        400,
    )

    good = token_for(client, key)
    check("the right key gets one", good.status_code, 200)
    check("as a bearer token", good.json()["token_type"], "Bearer")
    check("that expires", good.json()["expires_in"], fhir_api.TOKEN_SECONDS)
    check("with everything we grant by default", good.json()["scope"], "system/*.rs")


def test_the_records_need_the_token(check, connected):
    client, _store, key, _child, aid = connected
    where = f"/fhir/Encounter/{aid}"

    check("nothing without one", client.get(where).status_code, 401)
    check("nor with a made-up one", client.get(where, headers={"Authorization": "Bearer nonsense"}).status_code, 401)
    check(
        "and a refusal tells a FHIR client what it is",
        client.get(where).json()["resourceType"],
        "OperationOutcome",
    )
    check("with the token endpoint named", "Bearer" in client.get(where).headers.get("WWW-Authenticate", ""), True)

    got = client.get(where, headers=bearer(client, key))
    check("with a token it reads", got.status_code, 200)
    check("and nothing is cached", got.headers["Cache-Control"], "no-store")


def test_the_scopes_are_enforced(check, connected):
    """A scope that is not checked is decoration. A token for Patient must not read an
    Encounter."""
    client, _store, key, child, aid = connected
    only_patient = bearer(client, key, "system/Patient.rs")

    check(
        "the narrow token is narrow", token_for(client, key, "system/Patient.rs").json()["scope"], "system/Patient.rs"
    )
    check("it cannot read a check", client.get(f"/fhir/Encounter/{aid}", headers=only_patient).status_code, 403)
    check(
        "and says why",
        "system/Encounter.rs"
        in client.get(f"/fhir/Encounter/{aid}", headers=only_patient).json()["issue"][0]["diagnostics"],
        True,
    )
    check("but it can read the child", client.get(f"/fhir/Patient/{child.id}", headers=only_patient).status_code, 200)

    only_encounter = bearer(client, key, "system/Encounter.rs")
    check("and the other way round", client.get(f"/fhir/Patient/{child.id}", headers=only_encounter).status_code, 403)


def test_what_is_served_is_what_is_exported(check, connected, staff_conv):
    """The REST answer and the downloaded Bundle must be the same thing, or the two drift and
    one of them becomes wrong without anybody noticing."""
    client, store, key, child, aid = connected
    served = client.get(f"/fhir/Encounter/{aid}", headers=bearer(client, key)).json()
    exported = fhir.bundle(staff_conv.engine, store, aid)

    # Everything but the Bundle's own id, which is new on every export by design - the
    # envelope is a fresh thing each time, while everything inside it is stable.
    check(
        "the same Bundle",
        {k: v for k, v in served.items() if k != "id"},
        {k: v for k, v in exported.items() if k != "id"},
    )
    check(
        "and the resources in it keep their ids",
        served["entry"][0]["resource"]["id"],
        exported["entry"][0]["resource"]["id"],
    )
    check("which is a Bundle", served["resourceType"], "Bundle")
    check(
        "the Patient in it is the one the Patient endpoint gives",
        client.get(f"/fhir/Patient/{child.id}", headers=bearer(client, key)).json(),
        next(e["resource"] for e in served["entry"] if e["resource"]["resourceType"] == "Patient"),
    )


def test_a_child_s_checks_can_be_searched(check, connected):
    client, _store, key, child, _aid = connected
    found = client.get(f"/fhir/Encounter?patient={child.id}", headers=bearer(client, key))

    check("a searchset comes back", found.json()["type"], "searchset")
    check("every entry is an Encounter", {e["resource"]["resourceType"] for e in found.json()["entry"]}, {"Encounter"})
    check("a patient is required", client.get("/fhir/Encounter", headers=bearer(client, key)).status_code, 400)


def test_nothing_that_is_not_there_is_invented(check, connected):
    client, _store, key, _child, _aid = connected
    head = bearer(client, key)

    for where in ("/fhir/Encounter/ffffffffffffffffffffffffffffffff", "/fhir/Patient/ffffffffffffffffffffffffffffffff"):
        gone = client.get(where, headers=head)
        check(f"{where.split('/')[2]} that does not exist", gone.status_code, 404)
        check("as an OperationOutcome", gone.json()["resourceType"], "OperationOutcome")


def test_every_read_is_in_the_audit_log(check, connected):
    """Shalamar must be able to see exactly what their own system fetched, and when."""
    client, store, key, _child, aid = connected
    client.get(f"/fhir/Encounter/{aid}", headers=bearer(client, key))

    actions = [a for a in store.audit_between(None, None) if a["action"].startswith("fhir_")]
    check("the token is recorded", [a for a in actions if a["action"] == "fhir_token_issued"] != [], True)
    read = [a for a in actions if a["action"] == "fhir_read"]
    check("and so is the read", len(read) >= 1, True)
    check("naming what was fetched", "Encounter" in read[0]["detail"], True)
    check("under the name on the key", read[0]["actor"], "Shalamar IT")
    check("the audit chain still verifies", store.verify_audit()["ok"], True)
