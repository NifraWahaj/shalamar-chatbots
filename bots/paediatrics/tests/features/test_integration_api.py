"""The one address Shalamar's own system calls: a child's code, by MR number.

    uv run pytest tests/features/test_integration_api.py

Their front desk already types the child into Shalamar's system. Without this they would have
to find the same child on our pages to read the code out, which is the kind of double work
that gets a pilot abandoned. One MR number in, one code out - and nothing else, so a key that
leaked would be worth very little.

What this file holds the API to: the key is required and only a hash of it is kept; a wrong,
missing or switched-off key is one answer and tells the caller nothing; the cap stops anyone
walking through MR numbers; the code it hands back really works for that family; and every
call is in the Audit Log under the name on the key.
"""

import pytest
from fastapi.testclient import TestClient
from helpers import Chat, born, paediatric_calls

from shalamar import api_key, audit_log
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.staff import registration

API = "/api/integration/v1"
STAFF = {"name": "Nurse Test", "username": "nurse"}
PHONE = "923000005501"
MR = "MR-7781"


@pytest.fixture
def shalamar(staff_app, staff_conv):
    """Their system, with a live key, and one registered child to ask about."""
    store = staff_conv.store
    registration.register(store, STAFF, PHONE, MR, [{"name": "Hira", "dob": born(43), "mr": MR}])
    key, key_id = api_key.make(store, "Shalamar IT", by="a test")
    return TestClient(staff_app), store, key, key_id


def test_a_key_is_required(check, shalamar):
    client, _store, key, _ = shalamar
    where = f"{API}/children/{MR}/code"

    check("no key at all", client.post(where).status_code, 401)
    check("a wrong key", client.post(where, headers={api_key.HEADER: "shal_nonsense"}).status_code, 401)
    check("an empty key", client.post(where, headers={api_key.HEADER: ""}).status_code, 401)
    check(
        "every refusal says the same thing, so a guess learns nothing",
        {client.post(where, headers=h).json()["error"] for h in ({}, {api_key.HEADER: "shal_x"})},
        {"A valid API key is required."},
    )
    check(
        "and names the header an honest caller is missing",
        api_key.HEADER in client.post(where).headers.get("WWW-Authenticate", ""),
        True,
    )
    check("the right key gets in", client.post(where, headers={api_key.HEADER: key}).status_code, 200)


def test_only_a_hash_of_the_key_is_kept(check, shalamar):
    _, store, key, key_id = shalamar
    rows = store.api_keys()
    check("one key", len(rows), 1)
    check("the key itself is nowhere in the row", key in str(rows[0]), False)
    check("what is kept is its hash", rows[0]["key_hash"], api_key.hashed(key))
    check("which cannot be turned back into the key", len(rows[0]["key_hash"]), 64)
    check("the name is kept, for the Audit Log", rows[0]["name"], "Shalamar IT")
    check("and the id matches", rows[0]["id"], key_id)


def test_switching_a_key_off_takes_effect_at_once(check, shalamar):
    client, store, key, key_id = shalamar
    where = f"{API}/children/{MR}/code"
    check("works first", client.post(where, headers={api_key.HEADER: key}).status_code, 200)
    check("switched off", api_key.revoke(store, key_id, by="a test"), True)
    check("now refused", client.post(where, headers={api_key.HEADER: key}).status_code, 401)
    check("the record stays, because the Audit Log refers to it", len(store.api_keys()), 1)
    check("switching it off twice changes nothing", api_key.revoke(store, key_id), False)


def test_the_code_it_hands_back_really_works(check, shalamar, staff_conv):
    client, store, key, _ = shalamar
    got = client.post(f"{API}/children/{MR}/code", headers={api_key.HEADER: key})
    check("200", got.status_code, 200)
    body = got.json()
    check("the MR number asked for", body["mr"], MR)
    check("the child's name, to check it is the right one", body["child"], "Hira")
    check("a six-digit code", len(body["code"]), 6)
    check("how long it lasts", body["hours"], 24)
    check("and the wa.me link that carries it", body["qr_url"], child_codes.qr_url(body["code"]))

    # The whole point: the parent can actually use it.
    conv = Conversation(Engine(), store, require_enrolment=True)
    out = Chat(conv).handle("whatsapp", PHONE, body["code"])
    check("the family's number is let in by it", "Which language" in " ".join(r.text or "" for r in out), True)
    check(
        "and the child can be checked from then on",
        store.child_usable(store.children(store.household_for("phone", PHONE))[0].id),
        True,
    )


def test_a_child_already_using_the_chatbot_is_not_locked_out(check, shalamar):
    """The bug this test exists for. Issuing a code clears the child's access until the parent
    sends the new one. The API issued one on every call, so Shalamar's system reopening a
    patient screen - or simply retrying - cut a family off in the middle of an illness, with
    nothing at either end to say so. A child already using the chatbot is now refused."""
    client, store, key, _ = shalamar
    where = f"{API}/children/{MR}/code"
    first = client.post(where, headers={api_key.HEADER: key})
    check("the first call gives a code", first.status_code, 200)

    # The parent uses it: the child is now active.
    conv = Conversation(Engine(), store, require_enrolment=True)
    Chat(conv).handle("whatsapp", PHONE, first.json()["code"])
    kid = store.children(store.household_for("phone", PHONE))[0]
    check("the child is using the chatbot", store.child_usable(kid.id), True)

    again = client.post(where, headers={api_key.HEADER: key})
    check("asking again is refused, not answered", again.status_code, 409)
    check(
        "and says why, usefully for the desk",
        again.json()["error"],
        "That child is already using the chatbot. No code is needed.",
    )
    check("THE CHILD IS STILL USING THE CHATBOT", store.child_usable(kid.id), True)
    check(
        "and the refusal is in the Audit Log",
        "integration_code_not_needed" in [r[0] for r in store.db.execute("SELECT action FROM audit")],
        True,
    )


def test_issuing_a_code_is_a_post_not_a_get(check, shalamar):
    """A GET that retires the previous code could be repeated by a browser, a proxy or a retry."""
    client, _store, key, _ = shalamar
    where = f"{API}/children/{MR}/code"
    # 404 rather than 405: the staff server's catch-all answers any path the API does not take.
    # What matters is that a GET cannot issue a code.
    check("a GET gets no code", client.get(where, headers={api_key.HEADER: key}).status_code in (404, 405), True)
    answer = client.post(where, headers={api_key.HEADER: key})
    check("POST is", answer.status_code, 200)
    check("and a code is never cached", answer.headers.get("Cache-Control"), "no-store")
    missing = client.post(f"{API}/children/MR-NOBODY/code", headers={api_key.HEADER: key})
    check("nor is a refusal", missing.headers.get("Cache-Control"), "no-store")


def test_nothing_but_a_code_is_given_away(check, shalamar):
    client, _store, key, _ = shalamar
    body = client.post(f"{API}/children/{MR}/code", headers={api_key.HEADER: key}).json()
    check("no date of birth", "dob" in body, False)
    check("no phone number", any("92300" in str(v) for v in body.values()), False)
    check("no internal id", any(len(str(v)) == 32 for v in body.values()), False)
    check("just these fields", sorted(body), ["child", "code", "hours", "mr", "qr_url"])

    missing = client.post(f"{API}/children/MR-NOBODY/code", headers={api_key.HEADER: key})
    check("an MR number we do not have: 404", missing.status_code, 404)
    check("and nothing about why", missing.json()["error"], "No child with that MR number.")


def test_the_cap_stops_a_walk_through_mr_numbers(check, shalamar):
    client, _store, key, _ = shalamar
    where = f"{API}/children/{MR}/code"
    codes = {client.post(where, headers={api_key.HEADER: key}).status_code for _ in range(api_key.PER_MINUTE)}
    check(f"the first {api_key.PER_MINUTE} are answered", codes, {200})
    over = client.post(where, headers={api_key.HEADER: key})
    check("the next is refused", over.status_code, 429)
    check("and says what the cap is", str(api_key.PER_MINUTE) in over.json()["error"], True)


def test_every_call_is_in_the_audit_log(check, shalamar):
    client, store, key, _ = shalamar
    client.post(f"{API}/children/{MR}/code", headers={api_key.HEADER: key})
    client.post(f"{API}/children/MR-NOBODY/code", headers={api_key.HEADER: key})
    rows = [dict(r) for r in store.db.execute("SELECT action, detail FROM audit ORDER BY id")]
    actions = [r["action"] for r in rows]
    check("the key being made is recorded", "api_key_made" in actions, True)
    check("a code fetched is recorded", "integration_code_fetched" in actions, True)
    check("so is an MR number we did not have", "integration_code_missed" in actions, True)
    # As the Audit Log page shows it: the MR number is in the family's history, not the log.
    fetched = next(
        r for r in audit_log.rows(store, paediatric_calls(store)) if r["action"] == "integration_code_fetched"
    )
    check("named for whoever holds the key", "Shalamar IT" in fetched["detail"], True)
    check("with the MR number asked for", MR in fetched["detail"], True)
