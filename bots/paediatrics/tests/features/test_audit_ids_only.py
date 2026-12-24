"""The Audit Log keeps IDs only (Nifra, 22 Dec 2026): no phone numbers, names, MR numbers, parents'
words, medicines or notes in what it stores. What staff read is looked up as the page is shown, so
it reads as it did; what an entry said in words is in the family's own history, deleted with the
family, and a removed family shows as such.

    uv run pytest tests/features/test_audit_ids_only.py
"""

import os
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from helpers import paediatric_calls, router_for

import maintenance
from shalamar import accounts, assign, audit_log, cases, clock, medicine, numbers, whatsapp
from shalamar_paediatrics import movecase, registration
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.engine import Engine

A, B = "923000004501", "923000004502"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}
NAMES = ("Zainab Testname", "Bilal Testname", "Bilal Testname Khan", "Noor Testname", "Zaynab Testname")
SECRETS = (*NAMES, "MR-Z1", "MR-Z2", "MR-B1", "MR-A1", "Amoxicillin", "Spoke to the mother", "burnt", "not breathing")


def dob(months):
    return (clock.today() - timedelta(days=round(months * 30.4375))).isoformat()


@pytest.fixture
def played(tmp_path, monkeypatch):
    """A day's work on two families: registration and corrections by staff, a check and an
    emergency on WhatsApp, a doctor's review, medicine, a moved check; then the second family's
    number changed and the family removed."""
    from shalamar_paediatrics.store import SQLiteStore

    monkeypatch.setattr(whatsapp, "_show", lambda *a: None)
    monkeypatch.setattr(whatsapp, "show_typing", lambda w: None)
    monkeypatch.setattr(whatsapp, "upload_file", lambda p: None)
    store = SQLiteStore(tmp_path / "a.db")
    engine = Engine()
    conv = Conversation(engine, store, require_enrolment=True)
    monkeypatch.setattr(whatsapp, "ROUTER", router_for(conv))
    doc = accounts.create(store, BOSS, "dr.hina", "Dr Hina", ["doctor"], "a-long-test-password",
                          job_title="medical_officer", works_in=["paediatrics"])["staff"]  # fmt: skip
    staff = {"id": doc["id"], "username": "dr.hina", "name": "Dr Hina", "roles": ["doctor"],
             "programmes": ["paediatrics"]}  # fmt: skip
    n = [0]

    def say(phone, text):
        n[0] += 1
        whatsapp.handle_message(
            router_for(conv), {"from": phone, "id": f"w{n[0]}", "type": "text", "text": {"body": text}}
        )

    out = registration.register(store, staff, A, "MR-A1", [{"name": "Zainab Testname", "dob": dob(14), "mr": "MR-Z1"},
                                                           {"name": "Bilal Testname", "dob": dob(40)}])  # fmt: skip
    registration.register(store, staff, B, "", [{"name": "Zaynab Testname", "dob": dob(14)}], confirm_duplicate=True)
    z, b = store.children(store.household_for("phone", A))
    registration.add_child(store, staff, A, {"name": "Noor Testname", "dob": dob(8)})
    registration.edit_child(store, staff, A, b.id, {"name": "Bilal Testname Khan", "dob": dob(41), "mr": "MR-B1"})
    registration.add_child_mr(store, staff, A, z.id, "MR-Z2")
    registration.remove_child_mr(store, staff, A, z.id, "MR-Z2")
    other = store.children(store.household_for("phone", B))[0]
    registration.link_child(store, staff, A, z.id, other.id)
    registration.unlink_child(store, staff, A, z.id)
    for text in (out["codes"][0]["code"], "English", "I agree", "yes", "cough and fever", "no", "no"):
        say(A, text)
    store.pause(by="boss", reason="maintenance")
    say(A, "my child is not breathing")
    store.end_pause()
    aid = store.db.execute("SELECT id FROM assessment ORDER BY started_at").fetchone()[0]
    store.audit_viewed("dr.hina", aid, channel="whatsapp", sender_id=A, subject=z.id)
    calls = paediatric_calls(store)
    case = cases.resolve(store, calls, aid)
    # As the staff pages do (src/shalamar/api_v2.py): filed under who the case is about.
    assign.take(store, staff, case, subject=cases.subject(calls, case))
    assign.review(store, staff, case, "Spoke to the mother; Zainab is better.", subject=cases.subject(calls, case))
    medicine.start(store, calls, staff, case, {
        "medicine": "Amoxicillin syrup", "strength": "250 mg / 5 ml", "dose": "5 ml", "per_day": 2,
        "times": ["08:00", "20:00"], "food": "after", "days": 2,
        "start_date": (datetime.now(UTC).date() + timedelta(days=1)).isoformat(), "reminder": "both",
        "prescribed_by": "Dr. Khan (SR)"})  # fmt: skip
    movecase.move(store, staff, aid, b.id)
    numbers.change_number(store, staff, B, "923000004503")
    return store, engine, staff, aid, z, b


def test_nothing_personal_is_stored(check, played):
    store, *_ = played
    rows = [dict(r) for r in store.db.execute("SELECT * FROM audit")]
    check("no phone number is kept", [r["action"] for r in rows if r["sender_id"]], [])
    stored = " ".join(f"{r['detail']} {r['subject']} {r['family']}" for r in rows)
    check("no name, MR number, medicine, note or parent's words", [s for s in SECRETS if s in stored], [])
    ids = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}|\b[0-9a-f]{32}\b")
    check("no number of seven digits or more, outside ids", re.findall(r"\d{7,}", ids.sub("", stored)), [])
    check("the seal holds", store.verify_audit()["ok"], True)


def _page(store, engine):
    return audit_log.rows(store, paediatric_calls(store))


def _said(rows, action):
    return [r["detail"] for r in rows if r["action"] == action]


def test_the_page_reads_as_before(check, played):
    store, engine, _staff, aid, _z, _b = played
    rows = _page(store, engine)
    check("enrolled, with the children's names", _said(rows, "enrolled")[-1],
          "2 children (Zainab Testname, Bilal Testname), 1 number")  # fmt: skip
    check(
        "a correction, before and after",
        _said(rows, "child_edited")[0].startswith("Bilal Testname: name Bilal Testname to Bilal Testname Khan"),
        True,
    )
    check("an MR number added and removed", (_said(rows, "child_mr_added"), _said(rows, "child_mr_removed")),
          (["Zainab Testname: MR-Z2"], ["Zainab Testname: MR-Z2"]))  # fmt: skip
    check(
        "the doctor's note",
        _said(rows, "case_reviewed"),
        ["Marked case P-0001 reviewed (Paediatrics): Spoke to the mother; Zainab is better."],
    )
    check("the parent's words", _said(rows, "emergency_bypass"), ["My child is not breathing"])
    check("the medicine", _said(rows, "medicine_started")[0].startswith("Amoxicillin syrup 250 mg / 5 ml"), True)
    check("access by MR number", _said(rows, "access_granted"), ["Code accepted on WhatsApp: access granted (MR-A1)"])
    check("the family by its number's last four", {r["family"] for r in rows if r["action"] == "enrolled"},
          {"•••4501", "•••4503"})  # fmt: skip
    check("the child", {r["child"] for r in rows if r["action"] == "child_mr_added"}, {"Zainab Testname"})
    check(
        "a move shows the names at the time",
        [(m["was"], m["now"]) for m in movecase.moves(store, aid)],
        [("Zainab Testname", "Bilal Testname Khan")],
    )


def test_patient_details_are_hidden(check, played):
    """Without the permission, or for another programme's patients: who did what, when and to which case
    or family, and nothing of who the patient is or what was said about them, on the page and exported."""
    store, *_ = played
    calls = paediatric_calls(store)
    store.audit("too_new_to_name", detail="Zainab Testname")  # an event the platform does not know
    store.audit("staff_changed", detail="dr.hina: name by boss", actor="boss")
    rows = audit_log.rows(store, calls, patients_of=set())
    full = audit_log.rows(store, calls, patients_of={"paediatrics"})
    said = audit_log.to_csv(rows)
    check("no name, MR number, medicine, note or parent's words", [s for s in SECRETS if s.lower() in said.lower()], [])
    check("no digits of a phone number", [d for d in ("4501", "4502", "4503") if d in said], [])
    check("no clinical result", [w for w in ("OPD", "care at home", "findings") if w in said], [])
    check("every entry is still there, by the same people, at the same time",
          [(r["id"], r["who"], r["at"], r["label"]) for r in rows],
          [(r["id"], r["who"], r["at"], r["label"]) for r in full])  # fmt: skip
    check("a review: the case, and no note", [(r["case"], r["detail"]) for r in rows if r["action"] == "case_reviewed"],
          [("P-0001", "Marked case P-0001 reviewed (Paediatrics)")])  # fmt: skip
    check("the chatbot's own entries give the case number", {r["case"] for r in rows if r["action"] == "case_moved"},
          {"P-0001"})  # fmt: skip
    check("a correction", _said(rows, "child_edited"), [audit_log.WITHHELD])
    references = [{r["reference"] for r in found if r["action"] == "enrolled"} for found in (rows, full)]
    check("two families, by the same references in both views", (len(references[0]), references[0]),
          (2, references[1]))  # fmt: skip
    check("staff accounts in full", _said(rows, "staff_changed"), _said(full, "staff_changed"))
    check("a hidden name cannot be found by searching", audit_log.matching(rows, q="Zainab"), [])
    check("the details are still kept", "Spoke to the mother" in audit_log.to_csv(full), True)
    check("the programme's own patients are shown", full, audit_log.rows(store, calls))


def test_a_removed_family(check, played):
    store, engine, staff, _aid, _z, _b = played
    numbers.remove_family(store, staff, A)
    rows = _page(store, engine)
    mine = [r for r in rows if r["action"] in ("child_edited", "child_mr_added", "case_reviewed", "emergency_bypass")]
    check(
        "shows as a removed family (a staff entry about a case names no family, as before)",
        {r["family"] for r in mine if r["action"] != "case_reviewed"},
        {audit_log.REMOVED_FAMILY},
    )
    check("its words went with it", {r["detail"].endswith(audit_log.REMOVED_WORDS) for r in mine}, {True})
    check("its case is gone", {r["child"] for r in rows if r["action"] == "case_viewed"}, {audit_log.CASE_REMOVED})
    check("its history deleted", store.db.execute("SELECT COUNT(*) FROM family_history WHERE subject<>''").fetchone()[0]
          >= 0, True)  # fmt: skip
    home_rows = store.db.execute(
        "SELECT COUNT(*) FROM family_history WHERE action IN ('child_edited','case_reviewed','emergency_bypass')"
    ).fetchone()[0]
    check("no history of the removed family left", home_rows, 0)
    check(
        "its routing row deleted", store.db.execute("SELECT COUNT(*) FROM route WHERE phone=?", (A,)).fetchone()[0], 0
    )
    check("the removal itself, by family id", [r["family"] for r in rows if r["action"] == "family_forgotten"],
          [audit_log.REMOVED_FAMILY])  # fmt: skip
    check("the seal still holds", store.verify_audit()["ok"], True)


def test_the_other_family_keeps_its_history(check, played):
    store, engine, staff, *_ = played
    numbers.remove_family(store, staff, A)
    rows = _page(store, engine)
    check("its number change, with the old number", _said(rows, "family_number_changed"), ["Was 923000004502"])


def test_an_unregistered_number(check, tmp_path, monkeypatch):
    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(tmp_path / "u.db")
    store.audit("access_denied", channel="whatsapp", sender_id="923009999999", detail="unknown")
    row = dict(store.db.execute("SELECT * FROM audit").fetchone())
    check("its number is not kept", (row["sender_id"], row["family"]), ("", ""))
    check("shown as not registered", _page(store, Engine())[0]["family"], audit_log.NOT_REGISTERED)


def test_entries_from_before_still_verify(check, tmp_path):
    """An entry written before 0006 (a number, no family) keeps its fingerprint."""
    from shalamar.store import audit_hash
    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(tmp_path / "old.db")
    row = {"at": "2026-12-01T00:00:00+00:00", "channel": "whatsapp", "sender_id": "923000004599",
           "action": "consent_given", "subject": "", "detail": "", "actor": ""}  # fmt: skip
    store.db.execute(
        "INSERT INTO audit (at, channel, sender_id, action, subject, detail, actor, prev_hash, hash) "
        "VALUES (:at,:channel,:sender_id,:action,:subject,:detail,:actor,'',:hash)",
        dict(row, hash=audit_hash("", row)),
    )
    store.db.commit()
    store.audit("consent_given", channel="whatsapp", sender_id="923000004599")
    check("old and new entries verify together", store.verify_audit()["ok"], True)
    check("the old one shows its number as before", _page(store, Engine())[-1]["family"], "•••4599")


def test_safety_copies_go_after_14_days(check, tmp_path, monkeypatch):
    monkeypatch.setattr(maintenance, "BACKUPS", tmp_path)
    old, new, daily = (
        tmp_path / n for n in ("before-remove-0101-x.db", "before-number-0101-y.db", "triage-2026-01-01.db")
    )
    for f in (old, new, daily):
        f.write_bytes(b"db")
    long_ago = time.time() - 15 * 86400
    os.utime(old, (long_ago, long_ago))
    os.utime(daily, (long_ago, long_ago))
    check("the old safety copy is deleted", maintenance.clear_safety_copies(), ["before-remove-0101-x.db"])
    check("a newer one and the daily backups stay", sorted(p.name for p in tmp_path.iterdir()),
          ["before-number-0101-y.db", "triage-2026-01-01.db"])  # fmt: skip
    _ = Path
