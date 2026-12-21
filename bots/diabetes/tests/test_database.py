"""Local SQLite persistence: storing turns, resuming sessions, reporting."""

import json

import pytest
from fastapi.testclient import TestClient

from triage_bot.db.store import SqliteSessionStore
from triage_bot.orchestrator import Orchestrator, UserInput
from triage_bot.rules.definitions import RULES

from conftest import offline_nlu


@pytest.fixture
def store(tmp_path):
    return SqliteSessionStore(str(tmp_path / "test.db"))


@pytest.fixture
def bot(store):
    return Orchestrator(store=store, nlu=offline_nlu())


def run_to_tier3(bot, sid="s1"):
    bot.handle(sid, UserInput(text="I'm shaking and sweating"))
    bot.handle(sid, UserInput(text="I can't swallow"))


def test_schema_creates_all_tables(store):
    names = {r["name"] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "sessions", "turns", "messages", "facts", "state_changes",
            "rule_evaluations", "questions_asked", "decisions", "guard_violations"} <= names


def test_turn_is_stored_with_everything_the_audit_has(bot, store):
    bot.handle("s1", UserInput(text="I'm shaking"))
    turn = store.conn.execute("SELECT * FROM turns").fetchone()
    assert turn["turn_no"] == 1 and turn["outcome_kind"] == "question"
    assert json.loads(turn["audit_json"])["extracted_facts"] == {"shaking": "true"}

    facts = store.conn.execute("SELECT variable, value, source FROM facts").fetchall()
    assert ("shaking", "true") == (facts[0]["variable"], facts[0]["value"])
    assert facts[0]["source"].startswith("nlu")

    changes = store.conn.execute("SELECT * FROM state_changes").fetchall()
    assert (changes[0]["variable"], changes[0]["previous_value"], changes[0]["new_value"]) == \
           ("shaking", "unknown", "true")

    rules = {r["rule_id"]: r["status"] for r in store.conn.execute("SELECT * FROM rule_evaluations")}
    assert len(rules) == len(RULES) and rules["A3"] == "PENDING"

    q = store.conn.execute("SELECT * FROM questions_asked").fetchone()
    assert q["question_id"] == "safety_gate" and q["target_tier"] == 4 and q["why"]


def test_messages_stored_in_both_directions(bot, store):
    bot.handle("s1", UserInput(text="I'm shaking"))
    rows = store.transcript("s1")
    assert rows[0]["direction"] == "in" and rows[0]["body"] == "I'm shaking"
    assert any(r["direction"] == "out" and r["kind"] == "question" for r in rows)
    q = [r for r in rows if r["kind"] == "question"][0]
    assert q["question_id"] == "safety_gate"
    assert [o["id"] for o in json.loads(q["options_json"])][0] == "yes"


def test_decision_row_written(bot, store):
    run_to_tier3(bot)
    d = store.conn.execute("SELECT * FROM decisions").fetchone()
    assert d["tier"] == 4 and d["rule_id"] == "A3" and d["via"] == "rules"
    assert "G1" in json.loads(d["all_triggered_json"])


def test_session_snapshot_updated_each_turn(bot, store):
    bot.handle("s1", UserInput(text="I'm shaking"))
    row = store.conn.execute("SELECT * FROM sessions WHERE session_key = 's1'").fetchone()
    assert json.loads(row["state_json"])["shaking"] == "true"
    assert json.loads(row["pending_json"])["question_id"] == "safety_gate"
    assert row["status"] == "open" and row["turn_count"] == 1
    run_to_tier3(bot)
    row = store.conn.execute("SELECT * FROM sessions WHERE session_key = 's1'").fetchone()
    assert row["status"] == "decided" and json.loads(row["last_decision_json"])["tier"] == 4


def test_session_resumes_after_restart(tmp_path):
    path = str(tmp_path / "resume.db")
    first = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    first.handle("s1", UserInput(text="I'm extremely thirsty"))
    first.handle("s1", UserInput(question_id="safety_gate", option_ids=["yes"]))

    # a completely new process would do exactly this
    second = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    s = second.store.get("s1")
    assert s is not None
    assert s.state.get("thirst").value == "true"
    assert s.state.get("responding_normally").value == "true"
    assert s.pending.question_id == "safety_events"
    assert s.turn == 2 and s.greeted and len(s.audit) == 2

    # and the conversation carries on where it stopped
    r = second.handle("s1", UserInput(question_id="safety_events", option_ids=["none"]))
    assert r["question"]["id"] == "symptom_screen"
    assert second.store.get("s1").turn == 3


def test_question_history_survives_a_restart(tmp_path):
    path = str(tmp_path / "hist.db")
    first = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    first.handle("s1", UserInput(text="I'm shaking"))
    first.handle("s1", UserInput(question_id="safety_gate", option_ids=["not_sure"]))
    second = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    s = second.store.get("s1")
    assert s.history.unresolved_attempts["safety_gate"] == 1
    assert s.history.is_clarification("safety_gate")


def test_duplicate_whatsapp_message_still_ignored_after_restart(tmp_path):
    path = str(tmp_path / "dup.db")
    first = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    first.handle("92300", UserInput(text="hello", message_id="wamid.1"))
    second = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    r = second.handle("92300", UserInput(text="hello", message_id="wamid.1"))
    assert r.get("duplicate")


def test_summary_lists_sessions(bot, store):
    run_to_tier3(bot, "s1")
    bot.handle("s2", UserInput(text="hello"))
    rows = store.summary()
    assert {r["session_key"] for r in rows} == {"s1", "s2"}
    s1 = [r for r in rows if r["session_key"] == "s1"][0]
    assert s1["channel"] == "web" and json.loads(s1["last_decision_json"])["tier"] == 4


def test_persistence_failure_never_breaks_a_reply(bot, store, capsys):
    store.conn.close()  # simulate the database going away mid-conversation
    r = bot.handle("s1", UserInput(text="I can't swallow"))
    assert r["messages"] and r["decision_made"]  # the patient still gets an answer
    out = capsys.readouterr().out
    assert "could not" in out  # the failure is reported, not swallowed silently


def test_whatsapp_and_web_share_the_tables(tmp_path):
    store = SqliteSessionStore(str(tmp_path / "ch.db"), channel="web")
    bot = Orchestrator(store=store, nlu=offline_nlu())
    bot.handle("web-1", UserInput(text="hello"))
    store.get_or_create("923001234567", channel="whatsapp")
    bot.handle("923001234567", UserInput(text="I can't swallow", message_id="wamid.9"))
    channels = {r["channel"]: r["session_key"] for r in store.summary()}
    assert channels == {"web": "web-1", "whatsapp": "923001234567"}


# --- API level ----------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    from triage_bot.app import api
    store = SqliteSessionStore(str(tmp_path / "api.db"))
    monkeypatch.setattr(api, "orchestrator", Orchestrator(store=store, nlu=offline_nlu()))
    return TestClient(api.app), store


def test_history_endpoint_replays_a_conversation(client):
    c, _ = client
    c.post("/chat", json={"session_id": "w1", "text": "I'm shaking"})
    c.post("/chat", json={"session_id": "w1", "question_id": "safety_gate", "option_ids": ["yes"]})
    d = c.get("/history/w1").json()
    bodies = [m["body"] for m in d["messages"]]
    assert "I'm shaking" in bodies
    assert d["pending_question"]["id"] == "safety_events"
    assert d["decision_made"] is False
    # the replay contains no internal information
    assert "A3" not in json.dumps(d) and "PENDING" not in json.dumps(d)


def test_history_endpoint_404_for_unknown_session(client):
    c, _ = client
    assert c.get("/history/nope").status_code == 404


def test_audit_list_reads_from_the_database(client):
    c, _ = client
    c.post("/chat", json={"session_id": "w1", "text": "I can't swallow"})
    rows = c.get("/audit").json()["sessions"]
    assert rows[0]["session_id"] == "w1" and rows[0]["decision"]["tier"] == 4
    assert rows[0]["channel"] == "web"


def test_glucose_reading_survives_a_restart(tmp_path):
    path = str(tmp_path / "glucose.db")
    first = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    first.handle("s1", UserInput(text="my sugar is 420"))
    second = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    s = second.store.get("s1")
    assert s.state.glucose.mg_dl == 420 and s.state.get("glucose_reading_available").value == "true"


def test_pending_unit_survives_a_restart(tmp_path):
    path = str(tmp_path / "unit.db")
    first = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    first.handle("s1", UserInput(text="my sugar is 25"))
    second = Orchestrator(store=SqliteSessionStore(path), nlu=offline_nlu())
    s = second.store.get("s1")
    assert s.state.glucose_pending["value"] == 25 and s.state.get("glucose_unit_unclear").value == "true"
