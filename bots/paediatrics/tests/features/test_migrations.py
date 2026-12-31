"""The database's tables: created and changed only by the migrations (src/shalamar/migrate.py), the
platform's (migrations/) and each chatbot's own (the paediatric chatbot's:
bots/paediatrics/src/shalamar_paediatrics/store/migrations/), in one file.

    uv run pytest tests/features/test_migrations.py

A new database is created complete, with today's tables exactly; one from newer code is refused, and
so is one from before the fresh start; a migration that fails changes nothing;
two services opening the database at once migrate it once; each chain goes down and up again.
"""

import contextlib
import json
import shutil
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from shalamar import migrate
from shalamar_paediatrics.store import CHAIN as PAEDIATRIC
from shalamar_paediatrics.store import SQLiteStore

# The tables as the platform's first chain left them (0001 to 0008), before the fresh start.
BEFORE_STEP_6 = Path(__file__).with_name("schema_before_step6.json")


def _cols(path, table):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def _sql(path, *statements):
    with contextlib.closing(sqlite3.connect(path)) as db:
        for s in statements:
            db.execute(*s) if isinstance(s, tuple) else db.execute(s)
        db.commit()


def _schema(path) -> dict:
    """Each table's columns (name, type, not null, default, primary key), foreign keys and indexes."""
    with contextlib.closing(sqlite3.connect(path)) as db:
        out = {}
        tables = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "AND name NOT LIKE 'alembic_version%' ORDER BY name"
        ).fetchall()
        for (t,) in tables:
            cols = [list(r[1:]) for r in db.execute(f"PRAGMA table_info({t})")]
            fks = sorted([list(r[2:5]) for r in db.execute(f"PRAGMA foreign_key_list({t})")])
            idx = {}
            for r in db.execute(f"PRAGMA index_list({t})"):
                on = [c[2] for c in db.execute(f"PRAGMA index_info({r[1]})")]
                idx[r[1] if not r[1].startswith("sqlite_autoindex") else "auto:" + ",".join(on)] = [r[2], on]
            out[t] = {"columns": cols, "foreign_keys": fks, "indexes": dict(sorted(idx.items()))}
    return out


def _renamed(columns: list, old: str, new: str) -> list:
    return [[new, *c[1:]] if c[0] == old else c for c in columns]


def _today() -> dict:
    """The tables before the fresh start, in the platform's own names (pf0001): what an entry is
    about is its subject, messages and case assignments are under their case_ref, an alert has its
    case only once, and no programme is a default."""
    t = json.loads(BEFORE_STEP_6.read_text(encoding="utf-8"))
    for table in ("audit", "family_history"):
        t[table]["columns"] = _renamed(t[table]["columns"], "child_id", "subject")
    t["message"]["columns"] = _renamed(t["message"]["columns"], "assessment_id", "case_ref")
    del t["message"]["indexes"]["message_assessment"]
    t["message"]["indexes"]["message_case"] = [0, ["case_ref"]]
    t["case_assignment"]["columns"] = _renamed(t["case_assignment"]["columns"], "assessment_id", "case_ref")
    auto = t["case_assignment"]["indexes"].pop("auto:assessment_id")
    t["case_assignment"]["indexes"]["auto:case_ref"] = [auto[0], ["case_ref"]]
    # pf0014: nobody escalates a case, so who it came from is not kept.
    t["case_assignment"]["columns"] = [c for c in t["case_assignment"]["columns"] if c[0] != "escalated_from"]
    # pf0015: each number's answer to a chatbot's study, apart from its consent to use it.
    t["consent"]["columns"] += [["study", "INTEGER", 0, None, 0], ["study_at", "TEXT", 0, None, 0]]
    alert = [c for c in t["alert"]["columns"] if c[0] != "child_id"]
    alert = [["subject", "TEXT", 0, None, 0] if c[0] == "assessment_id" else c for c in alert]
    t["alert"]["columns"] = [[*c[:3], None, c[4]] if c[0] == "programme" else c for c in alert]
    for table in ("staff", "enrolment"):
        t[table]["columns"] = [[*c[:3], None, c[4]] if c[0] == "programmes" else c for c in t[table]["columns"]]
    # pf0003: which chatbot each message was for.
    t["message"]["columns"].append(["programme", "TEXT", 1, "''", 0])
    # pf0004: the people registered for a chatbot that keeps none of its own.
    t["person"] = {
        "columns": [
            ["id", "TEXT", 0, None, 1],
            ["programme", "TEXT", 1, None, 0],
            ["phone", "TEXT", 1, None, 0],
            ["details", "TEXT", 1, "'{}'", 0],
            ["added_by", "TEXT", 1, "''", 0],
            ["added_at", "TEXT", 1, None, 0],
        ],
        "foreign_keys": [],
        "indexes": {"auto:id": [1, ["id"]], "person_phone": [0, ["phone", "programme"]]},
    }
    # pf0005: messages Meta was told arrived, until each is handled; pf0017: and when each was sent.
    t["arrived"] = {
        "columns": [
            ["id", "TEXT", 0, None, 1],
            ["sender_id", "TEXT", 1, None, 0],
            ["at", "TEXT", 1, None, 0],
            ["sent_at", "INTEGER", 0, None, 0],
        ],
        "foreign_keys": [],
        "indexes": {"auto:id": [1, ["id"]]},
    }
    # pf0012: each reply, until it is sent; pf0013: and a while after.
    t["reply"] = {
        "columns": [
            ["id", "INTEGER", 0, None, 1],
            ["channel", "TEXT", 1, None, 0],
            ["sender_id", "TEXT", 1, None, 0],
            ["programme", "TEXT", 1, "''", 0],
            ["message_id", "TEXT", 1, "''", 0],
            ["case_ref", "TEXT", 0, None, 0],
            ["token", "TEXT", 1, "''", 0],
            ["items", "TEXT", 1, None, 0],
            ["sent", "INTEGER", 1, "0", 0],
            ["at", "TEXT", 1, None, 0],
            ["done_at", "TEXT", 0, None, 0],
        ],
        "foreign_keys": [],
        "indexes": {"reply_family": [0, ["channel", "sender_id"]]},
    }
    # pf0006 and pd0002: every chatbot's medicine reminders, in the platform's tables; the Paediatrics ones go.
    course, message = t.pop("medicine_course"), t.pop("medicine_prompt")
    course["columns"] = [
        ["id", "TEXT", 0, None, 1],
        ["programme", "TEXT", 1, None, 0],
        ["case_ref", "TEXT", 1, None, 0],
        ["case_number", "TEXT", 1, None, 0],
        ["subject", "TEXT", 1, "''", 0],
        ["name", "TEXT", 1, "''", 0],
        *course["columns"][3:],
    ]
    course["indexes"] = {
        "auto:id": [1, ["id"]],
        "idx_reminder_course_case": [0, ["programme", "case_ref"]],
        "idx_reminder_course_sender": [0, ["sender_id"]],
    }
    message["foreign_keys"] = [["reminder_course", "course_id", "id"]]
    message["indexes"] = {k.replace("medicine_prompt", "reminder_message"): v for k, v in message["indexes"].items()}
    t["reminder_course"], t["reminder_message"] = course, message
    # pf0007 and pd0003: the doctor's findings, in the platform's table, and the study's codes.
    del t["doctor_review"]
    t["doctor_finding"] = {
        "columns": [
            ["programme", "TEXT", 1, None, 1],
            ["case_ref", "TEXT", 1, None, 2],
            ["household_id", "TEXT", 1, None, 0],
            ["outcome", "TEXT", 0, None, 0],
            ["findings", "TEXT", 1, "''", 0],
            ["hospital", "TEXT", 0, None, 0],
            ["by_name", "TEXT", 1, None, 0],
            ["at", "TEXT", 1, None, 0],
        ],
        "foreign_keys": [],
        "indexes": {"auto:programme,case_ref": [1, ["programme", "case_ref"]]},
    }
    # pf0018: who recorded it, by username, so that only they may edit it.
    t["doctor_finding"]["columns"].append(["by_username", "TEXT", 1, "''", 0])
    # pf0008: a stop and a pause are each one chatbot's.
    hold, notice = t["hold"], t["unavailable_notice"]
    hold["columns"] = [["household_id", "TEXT", 1, None, 1], ["programme", "TEXT", 1, None, 2], *hold["columns"][1:]]
    hold["indexes"] = {"auto:household_id,programme": [1, ["household_id", "programme"]]}
    pause = t.pop("pause_all")
    t["pause"] = {
        "columns": [["programme", "TEXT", 0, None, 1], *pause["columns"][1:]],
        "foreign_keys": [],
        "indexes": {"auto:programme": [1, ["programme"]]},
    }
    # pf0011: a pause may let families finish a check. pd0004: which questions a check was started with.
    t["pause"]["columns"].append(["finishing", "INTEGER", 1, "0", 0])
    t["assessment"]["columns"].append(["questions_version", "TEXT", 0, None, 0])
    # pd0005: only registered children are checked, so no age, writer or
    # words waiting for a name are kept with a conversation.
    kept = [c for c in t["conversation"]["columns"] if c[0] not in ("pending_age", "speaker", "opening_text")]
    t["conversation"]["columns"] = kept
    # pd0006: the families' web app is not part of this system.
    del t["family_session"], t["push_subscription"]
    notice["columns"].insert(4, ["programme", "TEXT", 1, None, 5])
    key = ["kind", "since", "channel", "sender_id", "programme"]
    notice["indexes"] = {f"auto:{','.join(key)}": [1, key]}
    for table in t.values():
        table["indexes"] = dict(sorted(table["indexes"].items()))
    return t


def test_a_new_database(check, tmp_path):
    path = tmp_path / "new.db"
    check("is created at the newest migration", (migrate.upgrade(path), migrate.current(path)), (None, migrate.head()))
    check("with the platform's tables", {"household", "audit", "staff", "pause"} <= _tables(path), True)
    check("and none of a chatbot's", "child" in _tables(path), False)
    check("and opening it again changes nothing", migrate.upgrade(path), None)
    check("no backup of an empty database", (tmp_path / "backups").exists(), False)


def test_a_new_database_has_todays_tables_exactly(check, tmp_path):
    path = tmp_path / "both.db"
    SQLiteStore(path)
    check("each chain recorded in its own table", (migrate.current(path), migrate.current(path, PAEDIATRIC)),
          (migrate.head(), migrate.head(PAEDIATRIC)))  # fmt: skip
    check("the tables, columns, keys and indexes as before the fresh start, in the platform's own names",
          _schema(path), _today())  # fmt: skip


def _tables(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_a_database_from_newer_code_is_refused(check, tmp_path):
    path = tmp_path / "newer.db"
    migrate.upgrade(path)
    _sql(path, "UPDATE alembic_version SET version_num = '9999'")
    with pytest.raises(migrate.MigrationError, match="made by a newer version"):
        SQLiteStore(path)


def test_a_database_from_before_the_fresh_start_is_refused(check, tmp_path):
    path = tmp_path / "old.db"
    _sql(
        path,
        "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)",
        "INSERT INTO alembic_version VALUES ('0008')",
    )
    with pytest.raises(migrate.MigrationError, match="before the database was started afresh"):
        SQLiteStore(path)


def test_a_database_with_rows_is_copied_before_it_changes(check, tmp_path):
    """A chatbot's chain joining a database that already holds the platform's rows: copied first."""
    from shalamar.store import PlatformStore

    path = tmp_path / "rows.db"
    store = PlatformStore(path)
    store.enrol("923000009901", "", "", "2099-01-01T00:00:00+00:00", by="test", programmes={"paediatrics"})
    store.close()
    SQLiteStore(path)
    copies = [p.name for p in (tmp_path / "backups").glob("before-migration-*.db")]
    check("one copy, named for the chain and the step", [c.split("-2")[0] for c in copies],
          ["before-migration-paediatrics-none-to-pd0006"])  # fmt: skip


def test_each_chain_goes_down_and_up_again(check, tmp_path):
    from alembic import command

    path = tmp_path / "chains.db"
    SQLiteStore(path)
    command.downgrade(migrate._config(path, PAEDIATRIC), "base")
    check("the chatbot's tables go", ("child" in _tables(path), "household" in _tables(path)), (False, True))
    command.downgrade(migrate._config(path), "base")
    check("then the platform's", _tables(path) & {"household", "audit", "staff"}, set())
    SQLiteStore(path)
    check("and both come back as before", _schema(path), _today())


def test_a_stop_and_a_pause_from_before_carry_over(check, tmp_path):
    """pf0008: they were for every chatbot at once, and stay so, in either direction."""
    from alembic import command

    from shalamar.store import PlatformStore

    path = tmp_path / "stops.db"
    store = PlatformStore(path)
    store.enrol("923000009901", "", "", "2099-01-01T00:00:00+00:00", by="test", programmes={"paediatrics", "other"})
    home = store.household_for("whatsapp", "923000009901")
    store.close()
    command.downgrade(migrate._config(path), "pf0007")
    _sql(
        path,
        ("INSERT INTO hold (household_id, at, by, after_id) VALUES (?, '2026-12-01', 'Dr A', 7)", (home,)),
        "INSERT INTO pause_all (id, at, by, reason) VALUES (1, '2026-12-02', 'Admin', 'maintenance')",
        "INSERT INTO unavailable_notice VALUES ('pause', '2026-12-02', 'whatsapp', '923000009901', '2026-12-03')",
    )

    def rows(query):
        with contextlib.closing(sqlite3.connect(path)) as db:
            return db.execute(query).fetchall()

    command.upgrade(migrate._config(path), "head")
    check("stopped for each of the family's chatbots",
          rows("SELECT household_id, programme, at, by, after_id FROM hold ORDER BY programme"),
          [(home, "other", "2026-12-01", "Dr A", 7), (home, "paediatrics", "2026-12-01", "Dr A", 7)])  # fmt: skip
    check("the pause is still for every chatbot", rows("SELECT programme, at, by, reason FROM pause"),
          [("", "2026-12-02", "Admin", "maintenance")])  # fmt: skip
    check("a family told of it is told when it ends",
          rows("SELECT programme FROM unavailable_notice WHERE kind='pause' ORDER BY 1"), [("other",), ("paediatrics",)])  # fmt: skip
    command.downgrade(migrate._config(path), "pf0007")
    check("back: one stop, one pause", (rows("SELECT household_id, by FROM hold"), rows("SELECT by FROM pause_all")),
          ([(home, "Dr A")], [("Admin",)]))  # fmt: skip


def _database_before_the_starting_roles(path, held, saved=None):
    """A database at pf0008 with these accounts' roles, and a saved set of roles if given."""
    from alembic import command

    from shalamar.store import PlatformStore

    PlatformStore(path).close()
    command.downgrade(migrate._config(path), "pf0008")
    _sql(
        path,
        *[
            (
                "INSERT INTO staff (id, username, name, role, programmes, password_hash, created_at)"
                " VALUES (?, ?, ?, ?, 'paediatrics', 'x', 'now')",
                (name, name, name, role),
            )
            for name, role in held.items()
        ],
        *(
            [("INSERT INTO access_policy (policy, changed_at) VALUES (?, 'now')", (json.dumps(saved),))]
            if saved
            else []
        ),
    )


def _roles_held(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        return dict(db.execute("SELECT id, role FROM staff").fetchall())


def test_accounts_move_to_the_starting_roles(check, tmp_path):
    """pf0009: with no saved set. Communications is not turned into a role that opens cases."""
    from alembic import command

    path = tmp_path / "roles.db"
    _database_before_the_starting_roles(
        path, {"a": "doctor,front_desk", "b": "communications", "c": "communications,viewer", "d": "system_admin"}
    )
    command.upgrade(migrate._config(path), "head")
    check(
        "front desk renamed, communications dropped, the rest kept",
        _roles_held(path),
        {"a": "doctor,registration_officer", "b": "", "c": "viewer", "d": "system_admin"},
    )
    command.downgrade(migrate._config(path), "pf0008")
    check("and back", _roles_held(path)["a"], "doctor,front_desk")


def test_a_saved_set_of_roles_keeps_what_each_could_do(check, tmp_path):
    """pf0009: a permission that was split is given in all its parts, and nothing else changes."""
    from alembic import command

    from shalamar import permissions

    def role(title, *grants):
        return {"title": title, "description": "", "grants": list(grants)}

    path = tmp_path / "saved.db"
    before = {
        "roles": {
            "doctor": role("Doctor", "view_cases", "act_on_cases", "review_cases"),
            "front_desk": role("Front desk", "use_registry"),
            "communications": role("Communications", "send_announcements"),
            "system_admin": role("System administrator", "manage_access", "export_audit", "remove_family"),
        },
        "departments": {"it": "IT"},
        "job_titles": [
            {"id": "ro", "title": "RO", "short": "RO", "department": "it", "rank": 1, "roles": ["front_desk"]}
        ],
    }
    _database_before_the_starting_roles(path, {"a": "front_desk", "b": "communications"}, before)
    command.upgrade(migrate._config(path), "pf0009")

    def saved():
        with contextlib.closing(sqlite3.connect(path)) as db:
            return json.loads(db.execute("SELECT policy FROM access_policy").fetchone()[0])

    now = saved()
    check(
        "each role's permissions",
        {rid: sorted(r["grants"]) for rid, r in now["roles"].items()},
        {
            "doctor": ["act_on_cases", "record_findings", "review_cases", "view_cases", "withdraw_family"],
            "registration_officer": ["use_registry"],
            "communications": ["send_announcements"],
            "system_admin": [
                "all_programmes",
                "correct_number",
                "export_audit",
                "export_study",
                "manage_access",
                "remove_family",
            ],
        },
    )
    check("the job title starts with the renamed role", now["job_titles"][0]["roles"], ["registration_officer"])
    check(
        "an account keeps a role the saved set still has",
        _roles_held(path),
        {"a": "registration_officer", "b": "communications"},
    )
    command.downgrade(migrate._config(path), "pf0008")
    check("and back", saved(), before)
    command.upgrade(migrate._config(path), "head")
    check(
        "pf0016: no role keeps a permission to download or to read patients in the Audit Log",
        sorted(permissions.parse(saved()).roles["system_admin"].grants),
        ["all_programmes", "correct_number", "manage_access", "remove_family"],
    )


@pytest.mark.parametrize("chain", [None, PAEDIATRIC], ids=["platform", "paediatrics"])
def test_the_migrations_form_one_line(check, chain):
    script = migrate._script(chain)
    revisions = list(script.walk_revisions())
    first = "pf0001" if chain is None else "pd0001"
    check("one newest migration", len(script.get_heads()), 1)
    check("one first migration", [r.revision for r in revisions if r.down_revision is None], [first])
    check(
        "each file is named after its migration",
        [r.revision for r in revisions if not r.path.rsplit("/", 1)[-1].startswith(r.revision + "_")],
        [],
    )
    check("each says what it does", [r.revision for r in revisions if not (r.doc or "").strip()], [])


@pytest.fixture
def broken_migrations(tmp_path, monkeypatch):
    """This project's migrations, and one more that adds a column, then fails."""
    root = tmp_path / "project"
    shutil.copytree(migrate.ROOT / "migrations", root / "migrations", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(migrate.ALEMBIC_INI, root / "alembic.ini")
    (root / "migrations" / "versions" / "9001_broken.py").write_text(
        f'"""Adds a column, then fails."""\n'
        "from alembic import op\n\n"
        f"revision = '9001'\ndown_revision = {migrate.head()!r}\nbranch_labels = None\ndepends_on = None\n\n"
        "def upgrade():\n"
        "    op.get_bind().exec_driver_sql('ALTER TABLE staff ADD COLUMN half_done TEXT')\n"
        "    raise RuntimeError('this migration fails')\n\n"
        "def downgrade():\n    pass\n"
    )
    before = migrate.head()
    monkeypatch.setattr(migrate, "ALEMBIC_INI", root / "alembic.ini")
    monkeypatch.setattr(migrate, "PLATFORM", replace(migrate.PLATFORM, location=root / "migrations"))
    migrate._script.cache_clear()
    yield before  # the newest migration before the broken one
    migrate._script.cache_clear()


def test_a_migration_that_fails_changes_nothing(check, tmp_path, broken_migrations):
    path = tmp_path / "db.db"
    with pytest.raises(RuntimeError, match="this migration fails"):
        migrate.upgrade(path)
    check("the database stays at the migration before", migrate.current(path), broken_migrations)
    check("and the failed one's change is undone", "half_done" in _cols(path, "staff"), False)


def test_two_services_opening_it_at_once(check, tmp_path):
    path = tmp_path / "shared.db"
    errors = []

    def open_it():
        try:
            migrate.upgrade(path)
        except Exception as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("none fails", errors, [])
    check("the database is migrated, once", migrate.current(path), migrate.head())


def test_who_recorded_an_assessment_carries_over_by_username(check, tmp_path):
    """pf0018: an assessment recorded before takes the username of the one account with its name."""
    from alembic import command

    from shalamar.store import PlatformStore

    path = tmp_path / "findings.db"
    PlatformStore(path).close()
    command.downgrade(migrate._config(path), "pf0017")
    staff = "INSERT INTO staff (id, username, name, role, password_hash, created_at, programmes) VALUES (?, ?, ?, 'study_assessor', 'x', '2026-12-01', 'paediatrics')"
    finding = "INSERT INTO doctor_finding (programme, case_ref, household_id, by_name, at) VALUES ('paediatrics', ?, 'h', ?, '2026-12-01')"
    _sql(
        path,
        (staff, ("1", "dr.amna", "Dr Amna")),
        (staff, ("2", "dr.ali", "Dr Ali")),
        (staff, ("3", "dr.ali2", "Dr Ali")),
        (finding, ("c1", "Dr Amna")),
        (finding, ("c2", "Dr Ali")),
        (finding, ("c3", "Dr Gone")),
    )
    command.upgrade(migrate._config(path), "head")
    with contextlib.closing(sqlite3.connect(path)) as db:
        got = db.execute("SELECT case_ref, by_username FROM doctor_finding ORDER BY case_ref").fetchall()
    check("one account with the name: theirs; two, or none: nobody's", got, [("c1", "dr.amna"), ("c2", ""), ("c3", "")])
