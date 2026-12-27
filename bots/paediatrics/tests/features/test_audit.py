"""The audit log: who did what, before and after values, opening a case, and the seal
that shows an entry was changed or removed afterwards.

    uv run pytest tests/features/test_audit.py
"""

from datetime import date, timedelta

from helpers import paediatric_calls

from shalamar import accounts, audit_log
from shalamar_paediatrics.staff import child_records, registration
from shalamar_paediatrics.store import SQLiteStore

STAFF = {"name": "Dr. Test", "username": "drtest"}


def last(store, action):
    return store.db.execute("SELECT * FROM audit WHERE action=? ORDER BY id DESC LIMIT 1", (action,)).fetchone()


def _reseal(store):
    """Fingerprint every entry again, in order: what the app itself has no way to do."""
    from shalamar.store.base import audit_hash

    prev = ""
    for r in store.db.execute("SELECT * FROM audit ORDER BY id").fetchall():
        row = {k: r[k] for k in ("at", "channel", "sender_id", "action", "subject", "detail", "actor", "family")}
        h = audit_hash(prev, row)
        store.db.execute("UPDATE audit SET prev_hash=?, hash=? WHERE id=?", (prev, h, r["id"]))
        prev = h
    store.db.commit()


def test_audit(check, tmp_path):
    store = SQLiteStore(tmp_path / "audit.db")

    # 1. Who did it is its own column
    dob = (date.today() - timedelta(days=400)).isoformat()
    registration.register(store, STAFF, "923001110001", "", [{"name": "Amna", "dob": dob, "mr": ""}])
    check("registration recorded with who did it", last(store, "enrolled")["actor"], "drtest")
    store.audit("logout", detail="someone", actor="someone")
    check("an explicit actor is kept", last(store, "logout")["actor"], "someone")
    store.audit("completed_assessment", detail="x green")
    check("the chatbot's own events have no actor", last(store, "completed_assessment")["actor"], "")

    # 2. Before and after values
    kid = store.db.execute("SELECT id FROM child WHERE label='Amna'").fetchone()["id"]
    new_dob = (date.today() - timedelta(days=430)).isoformat()
    child_records.edit_child(store, STAFF, "923001110001", kid, {"name": "Amna", "dob": new_dob, "mr": "MR-9"})
    # As the Audit Log page shows it: the values are in the family's history, not the log.
    d = next(r["detail"] for r in audit_log.rows(store, paediatric_calls(store)) if r["action"] == "child_edited")
    check("a correction records the old and new date of birth", f"date of birth {dob} to {new_dob}" in d, True)
    check("and the MR added", "MR (none) to MR-9" in d, True)
    check("an unchanged name is not listed", "name " in d, False)

    admin_user = accounts.create(
        store,
        {"username": "boss", "id": "x"},
        "nurse1",
        "Nurse One",
        ["viewer"],
        "a-long-password-1",
        works_in=["paediatrics"],
    )
    sid = admin_user["staff"]["id"] if "staff" in admin_user else store.staff_by_username("nurse1")["id"]
    accounts.change(store, {"username": "boss", "id": "x"}, sid, chosen=["doctor", "viewer"], active=False)
    d = last(store, "staff_changed")["detail"]
    check("a staff change says from what to what", d, "nurse1: roles Viewer to Doctor, Viewer, switched off by boss")

    # 3. Opening a case: once per person per case every half hour
    n0 = store.db.execute("SELECT COUNT(*) FROM audit WHERE action='case_viewed'").fetchone()[0]
    first = store.audit_viewed("drtest", "a" * 32)
    again = store.audit_viewed("drtest", "a" * 32)
    other = store.audit_viewed("nurse1", "a" * 32)
    n1 = store.db.execute("SELECT COUNT(*) FROM audit WHERE action='case_viewed'").fetchone()[0]
    check("opening a case is recorded", first, True)
    check("the page refreshing does not record it again", again, False)
    check("another staff member opening it is recorded", other, True)
    check("two views recorded in all", n1 - n0, 2)

    # 4. The seal
    v = store.verify_audit()
    check("an untouched log is intact", v["ok"], True)
    mid = store.db.execute("SELECT id FROM audit ORDER BY id LIMIT 1 OFFSET 2").fetchone()["id"]
    store.db.execute("UPDATE audit SET detail='edited later' WHERE id=?", (mid,))
    store.db.commit()
    v = store.verify_audit()
    check("an entry changed afterwards is found", (v["ok"], v.get("broken_at")), (False, mid))
    _reseal(store)
    check("re-sealing makes it intact again", store.verify_audit()["ok"], True)
    store.db.execute("DELETE FROM audit WHERE id=?", (mid,))
    store.db.commit()
    v = store.verify_audit()
    check("an entry removed afterwards is found", v["ok"], False)
    _reseal(store)
    store.audit("login", detail="drtest", actor="drtest")
    check("new entries keep the chain going", store.verify_audit()["ok"], True)

    # 5. A date range
    rows = store.audit_between("2000-01-01T00:00:00", "2000-01-02T00:00:00")
    check("a range with nothing in it is empty", rows, [])
    check(
        "no range gives everything",
        len(store.audit_between(None, None)) == store.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0],
        True,
    )


def test_the_export_cannot_carry_a_formula(check, tmp_path):
    """Excel and Numbers run a cell that starts with = + - @, and quoting it does not stop them.

    Nothing reaching the export starts with one of those today: the family column is masked to
    its last four digits, and a failed sign-in is written as "Username tried: ...", so the typed
    text is never first in the cell. That is luck rather than design - a staff member or child
    named with a leading dash would be enough - so the export marks such a value as text.
    """
    from shalamar import audit_log

    store = SQLiteStore(tmp_path / "formula.db")
    accounts.login(store, "=cmd|'/c calc'!A1", "whatever")  # nobody is signed in to type this
    live = audit_log.to_csv(audit_log.rows(store, paediatric_calls(store)))
    check("the typed username is kept, so the log is still useful", "cmd|'/c calc'!A1" in live, True)
    check("and today it was never first in its cell anyway", '"=' in live, False)

    made_up = [
        {"at": "2025-11-12", "who": "-Ali", "label": "Signed in", "child": "=2+2",
         "case": "", "family": "+923001234567", "reference": "", "detail": "@SUM(A1)", "id": "1"}
    ]  # fmt: skip
    sheet = audit_log.to_csv(made_up)
    for value in ("-Ali", "=2+2", "+923001234567", "@SUM(A1)"):
        check(f"{value} is marked as text", f'"\'{value}"' in sheet, True)
    check("an ordinary value is left alone", '"Signed in"' in sheet, True)


def test_the_database_is_not_readable_by_other_accounts(check, tmp_path):
    """Every child's name, phone number and answers are in this file, and a computer may have
    other accounts on it. sqlite leaves its files at 644."""
    import stat

    folder = tmp_path / "private"
    store = SQLiteStore(folder / "triage.db")
    store.audit("login_failed", detail="force a write so the -wal file exists")

    check("the folder is the owner's alone", oct(stat.S_IMODE(folder.stat().st_mode)), "0o700")
    for part in ("", "-wal", "-shm"):
        path = folder / f"triage.db{part}"
        if path.exists():
            check(f"and so is triage.db{part}", oct(stat.S_IMODE(path.stat().st_mode)), "0o600")


def test_audit_details_read_as_words(check):
    """Found in a phone test: "1 children"."""
    from shalamar_paediatrics.staff import audit as paediatric_audit

    plain = lambda action, text: paediatric_audit._plain(action, text, "", {})  # noqa: E731
    check("one child, not children", plain("enrolled", "1 children (Ali), 1 numbers"), "1 child (Ali), 1 number")
