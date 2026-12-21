-- Local SQLite schema for the diabetes triage chatbot.
--
-- Design notes:
--   * one row per real event, so the database is a record of what happened,
--     not a second copy of the clinical logic
--   * `sessions.state_json` and `sessions.history_json` are the only snapshot
--     columns; they exist so a conversation can be resumed after a restart
--   * `channel` and `channel_user_id` on `users` keep the web UI and WhatsApp
--     in the same tables, so moving to real WhatsApp needs no schema change
--   * nothing here is required for triage: the engine still runs on the
--     in-memory Session object, and the database records the result

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    channel           TEXT NOT NULL,              -- 'web' | 'whatsapp'
    channel_user_id   TEXT NOT NULL,              -- browser chat id, or the WhatsApp number
    display_name      TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (channel, channel_user_id)
);

CREATE TABLE IF NOT EXISTS sessions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    session_key       TEXT NOT NULL UNIQUE,       -- what the orchestrator calls session_id
    user_id           INTEGER NOT NULL REFERENCES users(id),
    protocol_version  TEXT NOT NULL,
    started_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    turn_count        INTEGER NOT NULL DEFAULT 0,
    status            TEXT NOT NULL DEFAULT 'open',   -- 'open' | 'decided'
    greeted           INTEGER NOT NULL DEFAULT 0,
    state_json        TEXT NOT NULL DEFAULT '{}',     -- variable -> true/false/unknown
    history_json      TEXT NOT NULL DEFAULT '{}',     -- asked / unresolved_attempts
    pending_json      TEXT,                           -- question currently on screen
    last_decision_json TEXT
);

CREATE TABLE IF NOT EXISTS turns (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id        INTEGER NOT NULL REFERENCES sessions(id),
    turn_no           INTEGER NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    answered_question TEXT,
    nlu_mode          TEXT,
    scope_boundary    TEXT,
    current_tier      INTEGER,
    outcome_kind      TEXT,                           -- 'question' | 'decision' | 'no_matching_rule'
    audit_json        TEXT NOT NULL,                  -- the full audit record for this turn
    UNIQUE (session_id, turn_no)
);

CREATE TABLE IF NOT EXISTS messages (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id        INTEGER NOT NULL REFERENCES sessions(id),
    turn_id           INTEGER REFERENCES turns(id),
    direction         TEXT NOT NULL,                  -- 'in' | 'out'
    body              TEXT NOT NULL,
    kind              TEXT NOT NULL DEFAULT 'text',   -- 'text' | 'question'
    question_id       TEXT,
    options_json      TEXT,                           -- options shown with a question
    channel_message_id TEXT,                          -- WhatsApp wamid, for de-duplication
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS facts (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    variable          TEXT NOT NULL,
    value             TEXT NOT NULL,                  -- 'true' | 'false' | 'unknown'
    source            TEXT NOT NULL                   -- 'answer:<question>' | 'nlu:<extractor>'
);

CREATE TABLE IF NOT EXISTS state_changes (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    variable          TEXT NOT NULL,
    previous_value    TEXT NOT NULL,
    new_value         TEXT NOT NULL,
    source            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rule_evaluations (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    rule_id           TEXT NOT NULL,
    tier              INTEGER NOT NULL,
    status            TEXT NOT NULL,                  -- TRIGGERED / NOT_TRIGGERED / PENDING / NOT_APPLICABLE
    missing_json      TEXT                            -- unknowns that still matter
);

CREATE TABLE IF NOT EXISTS questions_asked (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    question_id       TEXT NOT NULL,
    target_rule       TEXT,
    target_tier       INTEGER,
    missing_json      TEXT,
    is_clarification  INTEGER NOT NULL DEFAULT 0,
    why               TEXT
);

CREATE TABLE IF NOT EXISTS decisions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    tier              INTEGER,
    rule_id           TEXT,
    reason_code       TEXT,
    via               TEXT,                           -- 'rules' | 'G4_unresolvable' | 'G4_unclassified'
    all_triggered_json TEXT,
    needs_clinician_review INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS guard_violations (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id           INTEGER NOT NULL REFERENCES turns(id),
    category          TEXT NOT NULL,
    detail_json       TEXT
);

CREATE INDEX IF NOT EXISTS ix_turns_session ON turns(session_id, turn_no);
CREATE INDEX IF NOT EXISTS ix_messages_session ON messages(session_id, id);
CREATE INDEX IF NOT EXISTS ix_messages_channel_id ON messages(channel_message_id);
CREATE INDEX IF NOT EXISTS ix_decisions_turn ON decisions(turn_id);
