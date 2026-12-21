"""HTTP API: /health, /banner, /chat, /webhook, /audit, UI pages."""

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from triage_bot.app import api
from triage_bot.orchestrator import Orchestrator

from conftest import offline_nlu


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "orchestrator", Orchestrator(nlu=offline_nlu()))
    return TestClient(api.app)


def wa_payload(wa_id, mid, text=None, interactive_id=None):
    msg = {"from": wa_id, "id": mid}
    if text is not None:
        msg.update(type="text", text={"body": text})
    else:
        msg.update(type="interactive", interactive={"type": "button_reply",
                                                    "button_reply": {"id": interactive_id, "title": "x"}})
    return {"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}


def test_health(client):
    d = client.get("/health").json()
    assert d["status"] == "ok" and d["approved_for_patient_use"] is False and d["nlu_mode"] == "keyword"
    assert d["rules_clinician_approved"] is True and "Revision 2" in d["protocol_version"]


def test_banner(client):
    assert "not for real patient use" in client.get("/banner").json()["banner"].lower()


def test_pages(client):
    page = client.get("/").text
    assert "<title>DiaCare by Shalamar Hospital</title>" in page
    assert "/audit" not in page and "/dev" not in page  # the patient page never calls developer endpoints
    # no approval label in the patient view (provenance stays in /rules, /dev and the docs)
    assert "banner" not in page and "Hafeeza" not in page and "approved by" not in page.lower()
    assert "Why this decision?" in page
    assert client.get("/dev").status_code == 200
    assert client.get("/rules").status_code == 200


def test_chat_flow(client):
    r = client.post("/chat", json={"session_id": "s1", "text": "I'm shaking"}).json()
    assert r["question"]["id"] == "safety_gate" and not r["decision_made"]
    # audio / question_audio: the optional Urdu voice notes (accessibility), never internal state
    assert set(r) == {"session_id", "messages", "question", "decision_made", "audio", "question_audio"}
    r = client.post("/chat", json={"session_id": "s1", "question_id": "safety_gate", "option_ids": ["no"]}).json()
    # emergency given first; the glucagon question (approved A3) comes only after it
    assert r["decision_made"] and r["question"]["id"] == "glucagon"
    assert "rescue 1122" in " ".join(r["messages"]).lower()
    # rule ids never appear in chat messages; they are only in the structured "Why this decision?" data
    assert "A3" not in json.dumps(r["messages"]) and "G1" not in json.dumps(r["messages"])
    assert r["rationale"]["rules"][0]["rule_id"] in ("A3", "G1") and r["decision_index"] == 0


def test_webhook_verify(client):
    ok = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "dev-verify-token",
                                        "hub.challenge": "123"})
    assert ok.status_code == 200 and ok.text == "123"
    bad = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong",
                                         "hub.challenge": "123"})
    assert bad.status_code == 403


def test_webhook_text_and_interactive(client, capsys):
    assert client.post("/webhook", json=wa_payload("9230001", "m1", text="I'm shaking")).json()["handled"] == 1
    out = capsys.readouterr().out
    assert "1. Yes" in out and "Reply with the number" in out  # numbered options for WhatsApp
    client.post("/webhook", json=wa_payload("9230001", "m2", interactive_id="safety_gate:no"))
    audit = client.get("/audit/9230001").json()
    assert audit["last_decision"]["tier"] == 4


def test_webhook_typed_number_answer(client):
    client.post("/webhook", json=wa_payload("9230002", "m1", text="I'm shaking"))
    client.post("/webhook", json=wa_payload("9230002", "m2", text="2"))  # "No" to awake question
    assert client.get("/audit/9230002").json()["last_decision"]["tier"] == 4


def test_webhook_idempotent(client):
    p = wa_payload("9230003", "dup", text="hello")
    client.post("/webhook", json=p)
    client.post("/webhook", json=p)
    assert len(client.get("/audit/9230003").json()["turns"]) == 1


def test_webhook_signature(client, monkeypatch):
    monkeypatch.setenv("WA_APP_SECRET", "s3cret")
    body = json.dumps(wa_payload("9230004", "m1", text="hi")).encode()
    assert client.post("/webhook", content=body, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    sig = hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    r = client.post("/webhook", content=body, headers={"X-Hub-Signature-256": f"sha256={sig}",
                                                       "Content-Type": "application/json"})
    assert r.status_code == 200


def test_webhook_ignores_status_callbacks(client):
    r = client.post("/webhook", json={"entry": [{"changes": [{"value": {"statuses": [{"id": "x"}]}}]}]})
    assert r.json() == {"status": "ok", "handled": 0}


def test_audit_endpoint(client):
    assert client.get("/audit/nobody").status_code == 404
    client.post("/chat", json={"session_id": "a1", "text": "I'm shaking"})
    client.post("/chat", json={"session_id": "a1", "question_id": "safety_gate", "option_ids": ["yes"]})
    d = client.get("/audit/a1").json()
    assert d["current_state"]["shaking"] == "true" and d["current_state"]["vomiting"] == "unknown"
    t = d["turns"][1]
    assert t["answered_question"] == "safety_gate"
    assert t["extracted_facts"]["responding_normally"] == "true"
    assert "A3" in t["rules_evaluated"] and t["question_selected"]["question_id"] == "safety_events"
    assert client.get("/audit").json()["sessions"][0]["session_id"] == "a1"


def test_webhook_glucose_reading_is_typed_not_numbered(client, capsys):
    wa = "9230009"
    for i, t in enumerate(["hi", "1", "none", "none", "yes", "1"]):  # gate yes, no events, no symptoms, diagnosed, has meter
        client.post("/webhook", json=wa_payload(wa, f"g{i}", text=t))
    out = capsys.readouterr().out
    assert "Type the number on your meter" in out
    client.post("/webhook", json=wa_payload(wa, "g9", text="420"))
    d = client.get(f"/audit/{wa}").json()
    assert d["glucose_reading"]["mg_dl"] == 420  # "420" is a reading, never option number 420


def test_rules_reference_api(client):
    d = client.get("/api/rules").json()
    ids = [r["id"] for r in d["rules"]]
    assert ids == ["A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "D1", "D2", "D3", "D4", "G1", "G2", "G3", "G4"]
    assert {b["engine_id"] for b in d["implementation"]["B3"]} == {"B3-ROUTINE", "B3-24H", "B3-SAMEDAY"}
    assert "Rescue 1122" in [r for r in d["rules"] if r["id"] == "A3"][0]["action"]
    assert len(d["references"]) == 12 and d["tiers"][2]["tier"] == "Tier 2-URGENT"


def test_rationale_can_be_switched_off(client, monkeypatch):
    from triage_bot import config
    monkeypatch.setattr(config, "SHOW_DECISION_RATIONALE", False)
    r = client.post("/chat", json={"session_id": "off", "text": "I can't swallow"}).json()
    assert r["decision_made"] and "rationale" not in r
