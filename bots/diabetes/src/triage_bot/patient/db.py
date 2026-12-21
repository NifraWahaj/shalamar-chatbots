"""SQLite connection and schema migrations for the DiaCare patient features.

Migrations are numbered and applied in order, once, inside a transaction; the
applied version is kept in schema_migrations. To change the schema, append a
new entry to MIGRATIONS (never edit an applied one).
"""

import sqlite3
import threading
from typing import List, Tuple

MIGRATIONS: List[Tuple[int, str, str]] = [
    (1, "patients, tokens, readings, medicines, reminder dispatch", """
CREATE TABLE patients (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    gender        TEXT NOT NULL,
    age           INTEGER NOT NULL,
    cnic          TEXT NOT NULL UNIQUE,          -- 12345-1234567-1
    phone         TEXT NOT NULL,                 -- E.164, +923001234567
    source        TEXT NOT NULL DEFAULT 'self',  -- 'self' | 'hospital'
    hospital_mrn  TEXT UNIQUE,                   -- set when linked to a hospital record
    is_demo       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- one row per signed-in device; only a SHA-256 of the token is stored
CREATE TABLE access_tokens (
    token_hash    TEXT PRIMARY KEY,
    patient_id    INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    last_used_at  TEXT
);
CREATE INDEX idx_tokens_patient ON access_tokens(patient_id);

CREATE TABLE glucose_readings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id    INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    client_id     TEXT,                          -- idempotency key from the form
    reading_date  TEXT NOT NULL,                 -- YYYY-MM-DD, Pakistan time
    reading_time  TEXT NOT NULL,                 -- HH:MM, 24 h
    value         REAL NOT NULL,                 -- as entered
    unit          TEXT NOT NULL CHECK (unit IN ('mg/dL', 'mmol/L')),
    value_mg_dl   REAL NOT NULL,                 -- canonical, for charts across units
    category      TEXT NOT NULL,
    notes         TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (patient_id, client_id)
);
CREATE INDEX idx_readings_patient_time ON glucose_readings(patient_id, reading_date, reading_time);

CREATE TABLE medicines (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id          INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    client_id           TEXT,
    name                TEXT NOT NULL,
    dose                TEXT NOT NULL,           -- exactly as prescribed, never parsed
    frequency           TEXT NOT NULL,           -- once | twice | three | custom
    meal_relation       TEXT,                    -- before | after | with | none
    start_date          TEXT NOT NULL,
    end_date            TEXT,
    paused              INTEGER NOT NULL DEFAULT 0,
    schedule_changed_at TEXT NOT NULL,           -- UTC; no reminder is sent for a time before this
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (patient_id, client_id)
);
CREATE INDEX idx_medicines_patient ON medicines(patient_id);

CREATE TABLE medicine_times (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id   INTEGER NOT NULL REFERENCES medicines(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    time          TEXT NOT NULL,                 -- HH:MM, 24 h, Pakistan time
    label         TEXT,
    UNIQUE (medicine_id, time)
);

-- one row per reminder the scheduler decided to send. The UNIQUE key is what
-- stops duplicates (several ticks, several workers, restarts). This is an
-- operational send log, not a dose history: nothing is recorded about whether
-- a medicine was taken, and the patient UI does not list it.
CREATE TABLE reminder_dispatch (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id         INTEGER NOT NULL,
    patient_id          INTEGER NOT NULL,
    scheduled_date      TEXT NOT NULL,
    scheduled_time      TEXT NOT NULL,
    medicine_name       TEXT NOT NULL,
    dose                TEXT NOT NULL,
    message             TEXT NOT NULL,
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    -- WhatsApp channel. Statuses: pending, skipped, dry_run, sent (accepted by
    -- the API), delivered / read (confirmed by a status webhook), failed
    wa_status           TEXT NOT NULL DEFAULT 'pending',
    wa_message_id       TEXT,
    wa_attempts         INTEGER NOT NULL DEFAULT 0,
    wa_next_attempt_at  TEXT,
    wa_error            TEXT,
    wa_status_at        TEXT,
    -- in-app channel: set when the open app has shown the reminder
    app_shown_at        TEXT,
    UNIQUE (medicine_id, scheduled_date, scheduled_time)
);
CREATE INDEX idx_dispatch_patient ON reminder_dispatch(patient_id, scheduled_date);
CREATE INDEX idx_dispatch_wa_msg ON reminder_dispatch(wa_message_id);
"""),
]


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)  # explicit transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


_migrate_lock = threading.Lock()


def migrate(conn: sqlite3.Connection) -> int:
    """Apply every migration not applied yet. Returns the schema version."""
    with _migrate_lock:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
                     "description TEXT NOT NULL, applied_at TEXT NOT NULL "
                     "DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))")
        done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
        for version, description, sql in MIGRATIONS:
            if version in done:
                continue
            conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in _statements(sql):
                    conn.execute(statement)
                conn.execute("INSERT INTO schema_migrations (version, description) VALUES (?, ?)",
                             (version, description))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return max([v for v, _, _ in MIGRATIONS] + [0])


def _statements(sql: str) -> List[str]:
    lines = [ln.split("--", 1)[0] for ln in sql.splitlines()]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
