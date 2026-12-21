"""DiaCare patient features: profile, blood sugar log, medicine reminders.

Record-keeping only: none of this reaches the triage engine. Covered here:
  - profile set-up / edit / persistence, Pakistani CNIC and mobile validation,
    one profile per CNIC, per-patient access (a token only ever sees its own data)
  - blood sugar readings: create / edit / delete, units, numeric-only values,
    technical limits, confirm-to-save unusual values, duplicates, filters
  - medicines: time slots per frequency, edit, pause / resume, delete
  - the reminder scheduler: Pakistan time, start / end dates, no duplicates
    (repeated ticks and restarts), pause / delete stop reminders, honest
    WhatsApp status, retries, the in-app channel
  - the web page: speaker icons instead of automatic voice notes
"""

import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from triage_bot import config
from triage_bot.app import api, patient_api, whatsapp
from triage_bot.patient import validation as V
from triage_bot.patient.reminders import ReminderScheduler, reminder_text
from triage_bot.patient.store import PatientStore

PKT = V.PKT
WEB = Path(__file__).resolve().parents[1] / "src" / "triage_bot" / "web"
PROFILE = {"full_name": "Test Patient", "gender": "Male", "age": "40", "cnic": "35202-1234567-1", "phone": "0301-2345678"}


@pytest.fixture
def store(tmp_path):
    return PatientStore(str(tmp_path / "diacare.db"))


@pytest.fixture
def client(store, monkeypatch):
    monkeypatch.setattr(patient_api.state, "store", store)
    monkeypatch.setattr(patient_api.state, "scheduler", None)
    return TestClient(api.app)


def register(client, **over):
    r = client.post("/api/profile", json={**PROFILE, **over})
    assert r.status_code == 201, r.json()
    return {"Authorization": "Bearer " + r.json()["token"]}


def yesterday():
    return (V.now_pk().date() - timedelta(days=1)).isoformat()


def today():
    return V.now_pk().date().isoformat()


# ============================================================================ profile

def test_register_and_read_profile(client):
    h = register(client)
    p = client.get("/api/me", headers=h).json()["profile"]
    assert p["full_name"] == "Test Patient" and p["first_name"] == "Test"
    assert p["cnic"] == "35202-1234567-1" and p["phone"] == "0301-2345678" and p["age"] == 40
    assert p["source"] == "self" and not p["is_demo"]


def test_profile_persists_across_restart(client, store, tmp_path):
    h = register(client)
    fresh = PatientStore(store.path)  # a new process opening the same database
    row = fresh.patient_for_token(h["Authorization"][7:])
    assert row is not None and row["full_name"] == "Test Patient"


def test_profile_validation_messages(client):
    r = client.post("/api/profile", json={"full_name": "A1", "gender": "x", "age": "4o", "cnic": "1234", "phone": "12345"})
    assert r.status_code == 422
    assert set(r.json()["errors"]) == {"full_name", "gender", "age", "cnic", "phone"}
    r = client.post("/api/profile", json={})
    assert r.json()["errors"]["full_name"] == "Please enter your full name."


@pytest.mark.parametrize("raw,ok", [("35202-1234567-1", "35202-1234567-1"), ("3520212345671", "35202-1234567-1"),
                                    ("35202 1234567 1", "35202-1234567-1"), ("05202-1234567-1", None),
                                    ("3520-21234567-1", None), ("352021234567", None), ("35202-123456A-1", None)])
def test_cnic_format(raw, ok):
    assert V.clean_cnic(raw) == ok


@pytest.mark.parametrize("raw,ok", [("0300-1234567", "+923001234567"), ("03001234567", "+923001234567"),
                                    ("+92 300 1234567", "+923001234567"), ("923001234567", "+923001234567"),
                                    ("00923001234567", "+923001234567"), ("3001234567", "+923001234567"),
                                    ("042-35761234", None), ("0300-123456", None), ("phone", None)])
def test_pakistani_mobile_format(raw, ok):
    assert V.clean_phone(raw) == ok


def test_one_profile_per_cnic(client):
    register(client)
    r = client.post("/api/profile", json={**PROFILE, "full_name": "Someone Else"})
    assert r.status_code == 409 and "cnic" in r.json()["errors"]
    assert "Test Patient" not in r.text  # nothing about the existing profile is revealed


def test_setup_again_on_a_registered_device_updates_instead_of_duplicating(client, store):
    h = register(client)
    r = client.post("/api/profile", headers=h, json={**PROFILE, "age": "41"})
    assert r.status_code == 200 and r.json()["profile"]["age"] == 41
    assert store._one("SELECT COUNT(*) AS n FROM patients")["n"] == 1


def test_edit_profile(client):
    h = register(client)
    r = client.put("/api/me", headers=h, json={**PROFILE, "full_name": "Mr Test Patient", "phone": "+923331112222"})
    p = r.json()["profile"]
    assert p["full_name"] == "Mr Test Patient" and p["first_name"] == "Test" and p["phone"] == "0333-1112222"
    assert client.put("/api/me", headers=h, json={**PROFILE, "age": ""}).status_code == 422


def test_edit_cannot_take_another_patients_cnic(client):
    register(client)
    h2 = register(client, cnic="61101-7654321-9")
    assert client.put("/api/me", headers=h2, json={**PROFILE}).status_code == 409


def test_unauthenticated_and_foreign_access(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    a = register(client)
    b = register(client, cnic="61101-7654321-9")
    rid = client.post("/api/me/readings", headers=a, json=_reading()).json()["reading"]["id"]
    mid = client.post("/api/me/medicines", headers=a, json=_med()).json()["medicine"]["id"]
    assert client.get("/api/me/readings", headers=b).json()["readings"] == []
    assert client.put(f"/api/me/readings/{rid}", headers=b, json=_reading()).status_code == 404
    assert client.delete(f"/api/me/readings/{rid}", headers=b).status_code == 404
    assert client.post(f"/api/me/medicines/{mid}/pause", headers=b).status_code == 404
    assert client.delete(f"/api/me/medicines/{mid}", headers=b).status_code == 404
    assert len(client.get("/api/me/readings", headers=a).json()["readings"]) == 1


def test_tokens_are_stored_hashed(client, store):
    h = register(client)
    token = h["Authorization"][7:]
    stored = [r["token_hash"] for r in store._all("SELECT token_hash FROM access_tokens")]
    assert token not in stored and len(stored[0]) == 64


def test_logout(client):
    h = register(client)
    assert client.post("/api/me/logout", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).status_code == 401


def test_demo_patient(client, store):
    r = client.post("/api/demo/session").json()
    p = r["profile"]
    assert p["is_demo"] and p["registered_with_hospital"] and p["first_name"] == "Ayesha"
    # opening it twice reuses the one isolated demo record
    client.post("/api/demo/session")
    assert store._one("SELECT COUNT(*) AS n FROM patients WHERE is_demo = 1")["n"] == 1


def test_demo_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_PATIENT_ENABLED", False)
    assert client.post("/api/demo/session").status_code == 404


@pytest.mark.parametrize("full,first", [("Ayesha Khan", "Ayesha"), ("Dr. Imran Ali", "Imran"), ("Syeda Fatima Zahra", "Fatima"),
                                        ("Muhammad Usman", "Muhammad")])
def test_first_name_for_the_welcome(full, first):
    assert V.first_name(full) == first


# ============================================================================ blood sugar

def _reading(**over):
    # yesterday: every time of day is in the past whenever the suite runs (a reading
    # "today at 08:00" would be a future time if the tests ran just after midnight)
    base = {"date": yesterday(), "time": "08:00", "value": "145", "unit": "mg/dL", "category": "fasting"}
    return {**base, **over}


def test_add_readings_same_day_and_historical(client):
    h = register(client)
    for t, v in (("07:30", "110"), ("10:15", "160"), ("21:00", "132")):
        assert client.post("/api/me/readings", headers=h, json=_reading(time=t, value=v)).status_code == 201
    old = (V.now_pk().date() - timedelta(days=40)).isoformat()
    assert client.post("/api/me/readings", headers=h, json=_reading(date=old, category="random")).status_code == 201
    rs = client.get("/api/me/readings", headers=h).json()["readings"]
    assert len(rs) == 4
    assert [r["time"] for r in rs[:3]] == ["21:00", "10:15", "07:30"]  # newest first
    assert rs[-1]["date"] == old


@pytest.mark.parametrize("value", ["14A", "A", "1e2", "-5", "12.3.4", "abc", " ", ""])
def test_value_must_be_numeric(client, value):
    h = register(client)
    r = client.post("/api/me/readings", headers=h, json=_reading(value=value))
    assert r.status_code == 422 and "value" in r.json()["errors"]


def test_empty_value_is_never_saved_as_zero(client, store):
    h = register(client)
    assert client.post("/api/me/readings", headers=h, json=_reading(value=None)).status_code == 422
    assert store._one("SELECT COUNT(*) AS n FROM glucose_readings")["n"] == 0


def test_units_and_decimals(client):
    h = register(client)
    assert client.post("/api/me/readings", headers=h, json=_reading(value="145.5")).status_code == 422  # mg/dL: whole numbers
    r = client.post("/api/me/readings", headers=h, json=_reading(value="8.1", unit="mmol/L", time="09:00"))
    assert r.status_code == 201
    rd = r.json()["reading"]
    assert rd["value"] == 8.1 and rd["unit"] == "mmol/L" and rd["value_mg_dl"] == pytest.approx(145.8)
    assert client.post("/api/me/readings", headers=h, json=_reading(value="8.15", unit="mmol/L")).status_code == 422
    assert client.post("/api/me/readings", headers=h, json=_reading(value="8,4", unit="mmol/L", time="09:30")).status_code == 201
    assert client.post("/api/me/readings", headers=h, json=_reading(unit="mg/dl")).status_code == 422


def test_impossible_values_rejected(client):
    h = register(client)
    lo, hi = config.GLUCOSE_ENTRY_LIMITS_MG_DL
    for v in (str(int(lo) - 1), str(int(hi) + 1), "0", "5000"):
        r = client.post("/api/me/readings", headers=h, json=_reading(value=v))
        assert r.status_code == 422 and r.json()["code"] == "invalid", v
    assert client.post("/api/me/readings", headers=h, json=_reading(value="60", unit="mmol/L")).status_code == 422


def test_unusual_value_needs_confirmation_then_saves(client):
    h = register(client)
    r = client.post("/api/me/readings", headers=h, json=_reading(value="700"))
    assert r.status_code == 422 and r.json()["code"] == "needs_confirmation"
    assert "check" in r.json()["message"]
    r = client.post("/api/me/readings", headers=h, json=_reading(value="700", confirm_unusual=True))
    assert r.status_code == 201 and r.json()["reading"]["value"] == 700
    assert client.post("/api/me/readings", headers=h, json=_reading(value="15", time="06:00")).json()["code"] == "needs_confirmation"


def test_no_clinical_wording_on_readings(client):
    """Recording only: no low / normal / high labels and no target band unless clinically approved."""
    h = register(client)
    r = client.post("/api/me/readings", headers=h, json=_reading(value="300")).json()
    assert not re.search(r"\b(low|normal|high|hypo|hyper)\b", str(r).lower())
    assert client.get("/api/app-config").json()["glucose"]["target_band"] is None


def test_future_and_invalid_dates_rejected(client):
    h = register(client)
    tomorrow = (V.now_pk().date() + timedelta(days=1)).isoformat()
    assert "date" in client.post("/api/me/readings", headers=h, json=_reading(date=tomorrow)).json()["errors"]
    later = (V.now_pk() + timedelta(hours=2))
    if later.date() == V.now_pk().date():
        assert "time" in client.post("/api/me/readings", headers=h, json=_reading(date=today(), time=later.strftime("%H:%M"))).json()["errors"]
    assert "date" in client.post("/api/me/readings", headers=h, json=_reading(date="2026-02-30")).json()["errors"]
    assert "time" in client.post("/api/me/readings", headers=h, json=_reading(time="25:00")).json()["errors"]
    assert "category" in client.post("/api/me/readings", headers=h, json=_reading(category="lunch")).json()["errors"]


def test_duplicate_submissions(client):
    h = register(client)
    first = client.post("/api/me/readings", headers=h, json=_reading(client_id="form-1"))
    again = client.post("/api/me/readings", headers=h, json=_reading(client_id="form-1"))
    assert first.status_code == 201 and again.status_code == 200 and again.json()["created"] is False
    assert again.json()["reading"]["id"] == first.json()["reading"]["id"]
    # the same reading typed again in a new form is caught too
    assert client.post("/api/me/readings", headers=h, json=_reading(client_id="form-2")).status_code == 409
    assert len(client.get("/api/me/readings", headers=h).json()["readings"]) == 1


def test_edit_and_delete_reading(client):
    h = register(client)
    rid = client.post("/api/me/readings", headers=h, json=_reading()).json()["reading"]["id"]
    r = client.put(f"/api/me/readings/{rid}", headers=h, json=_reading(value="7.0", unit="mmol/L", category="after_lunch", notes="after a walk"))
    rd = r.json()["reading"]
    assert rd["unit"] == "mmol/L" and rd["category"] == "after_lunch" and rd["notes"] == "after a walk"
    # editing runs the same validation
    assert client.put(f"/api/me/readings/{rid}", headers=h, json=_reading(value="12B")).status_code == 422
    assert client.put(f"/api/me/readings/{rid}", headers=h, json=_reading(value="900")).json()["code"] == "needs_confirmation"
    assert client.delete(f"/api/me/readings/{rid}", headers=h).status_code == 200
    assert client.delete(f"/api/me/readings/{rid}", headers=h).status_code == 404
    assert client.get("/api/me/readings", headers=h).json()["readings"] == []


def test_reading_filters(client):
    h = register(client)
    d = V.now_pk().date()
    for days, cat in ((0, "fasting"), (3, "after_lunch"), (10, "fasting"), (20, "random")):
        # 00:00 so today's reading is never in the future, whatever time the suite runs
        client.post("/api/me/readings", headers=h, json=_reading(date=(d - timedelta(days=days)).isoformat(), time="00:00", category=cat))
    def get(**q):
        return client.get("/api/me/readings", headers=h, params=q).json()["readings"]
    week = (d - timedelta(days=6)).isoformat()
    assert len(get(**{"from": week, "to": d.isoformat()})) == 2
    assert len(get(**{"from": (d - timedelta(days=13)).isoformat(), "to": d.isoformat()})) == 3
    assert len(get(category="fasting")) == 2
    assert len(get(category="fasting,random")) == 3
    assert client.get("/api/me/readings", headers=h, params={"from": "x"}).status_code == 422
    assert client.get("/api/me/readings", headers=h, params={"from": d.isoformat(), "to": week}).status_code == 422
    assert client.get("/api/me/readings", headers=h, params={"category": "lunch"}).status_code == 422


def test_reading_notes_limit(client):
    h = register(client)
    assert client.post("/api/me/readings", headers=h, json=_reading(notes="x" * 301)).status_code == 422


# ============================================================================ medicines

def _med(**over):
    base = {"name": "Metformin", "dose": "500 mg", "frequency": "twice", "meal_relation": "after",
            "times": [{"time": "08:00", "label": "Morning"}, {"time": "20:00", "label": None}], "start_date": today()}
    return {**base, **over}


@pytest.mark.parametrize("freq,n", [("once", 1), ("twice", 2), ("three", 3)])
def test_slots_must_match_frequency(client, freq, n):
    h = register(client)
    times = [{"time": f"{8 + 4 * i:02d}:00"} for i in range(n)]
    assert client.post("/api/me/medicines", headers=h, json=_med(frequency=freq, times=times)).status_code == 201
    for wrong in (n - 1, n + 1):
        if wrong < 1:
            continue
        bad = [{"time": f"{6 + 2 * i:02d}:30"} for i in range(wrong)]
        assert client.post("/api/me/medicines", headers=h, json=_med(frequency=freq, times=bad)).status_code == 422


def test_custom_schedule(client):
    h = register(client)
    times = [{"time": t, "label": l} for t, l in (("06:00", None), ("11:00", "Late morning"), ("16:00", None), ("22:30", "Before bed"))]
    r = client.post("/api/me/medicines", headers=h, json=_med(frequency="custom", times=times, name="Insulin glargine", dose="10 units"))
    m = r.json()["medicine"]
    assert r.status_code == 201 and len(m["times"]) == 4 and m["dose"] == "10 units"
    too_many = [{"time": f"{i + 1:02d}:00"} for i in range(config.REMINDER_CUSTOM_MAX_TIMES + 1)]
    assert client.post("/api/me/medicines", headers=h, json=_med(frequency="custom", times=too_many)).status_code == 422


def test_medicine_validation(client):
    h = register(client)
    e = client.post("/api/me/medicines", headers=h, json={}).json()["errors"]
    assert {"name", "dose", "frequency", "times", "start_date"} <= set(e)
    same = [{"time": "08:00"}, {"time": "08:00"}]
    assert "times" in client.post("/api/me/medicines", headers=h, json=_med(times=same)).json()["errors"]
    assert "times.1" in client.post("/api/me/medicines", headers=h, json=_med(times=[{"time": "08:00"}, {"time": "8pm"}])).json()["errors"]
    yesterday = (V.now_pk().date() - timedelta(days=1)).isoformat()
    assert "end_date" in client.post("/api/me/medicines", headers=h, json=_med(end_date=yesterday)).json()["errors"]
    assert "meal_relation" in client.post("/api/me/medicines", headers=h, json=_med(meal_relation="sometimes")).json()["errors"]


def test_dose_is_kept_exactly_as_entered(client):
    h = register(client)
    m = client.post("/api/me/medicines", headers=h, json=_med(dose="1 tablet (500 mg)")).json()["medicine"]
    assert m["dose"] == "1 tablet (500 mg)"


def test_edit_pause_resume_delete_medicine(client):
    h = register(client)
    mid = client.post("/api/me/medicines", headers=h, json=_med()).json()["medicine"]["id"]
    m = client.put(f"/api/me/medicines/{mid}", headers=h,
                   json=_med(frequency="three", times=[{"time": "07:00"}, {"time": "14:00"}, {"time": "21:00"}])).json()["medicine"]
    assert [t["time"] for t in m["times"]] == ["07:00", "14:00", "21:00"]
    assert client.post(f"/api/me/medicines/{mid}/pause", headers=h).json()["medicine"]["paused"] is True
    assert client.post(f"/api/me/medicines/{mid}/resume", headers=h).json()["medicine"]["paused"] is False
    assert client.delete(f"/api/me/medicines/{mid}", headers=h).status_code == 200
    assert client.get("/api/me/medicines", headers=h).json()["medicines"] == []


def test_medicine_idempotent_submit(client):
    h = register(client)
    a = client.post("/api/me/medicines", headers=h, json=_med(client_id="m-1"))
    b = client.post("/api/me/medicines", headers=h, json=_med(client_id="m-1"))
    assert a.status_code == 201 and b.status_code == 200 and len(client.get("/api/me/medicines", headers=h).json()["medicines"]) == 1


# ============================================================================ reminder scheduler

class FakeSender:
    def __init__(self, fail=0):
        self.sent, self.fail = [], fail

    def __call__(self, to, text, params):
        if self.fail:
            self.fail -= 1
            return {"ok": False, "error": "HTTP 500 test"}
        self.sent.append((to, text, params))
        return {"ok": True, "status": "sent", "message_id": f"wamid.{len(self.sent)}"}


def _setup_med(store, **over):
    pid = store.register(V.validate_profile(PROFILE))[0]["id"]
    v = V.validate_medicine({**_med(start_date="2026-01-01"), **over})
    mid = store.add_medicine(pid, v)[0]["id"]
    # the schedule existed well before the times tested below
    store.conn.execute("UPDATE medicines SET schedule_changed_at = '2025-12-31T00:00:00Z'")
    return pid, mid


def at(day, hhmm):
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=PKT)


def test_reminder_sent_at_its_time_once(store):
    _, mid = _setup_med(store)
    s = FakeSender()
    sch = ReminderScheduler(store, sender=s)
    assert sch.tick(at("2026-03-10", "07:59"))["claimed"] == 0
    st = sch.tick(at("2026-03-10", "08:00"))
    assert st["claimed"] == 1 and st["sent"] == 1
    to, text, params = s.sent[0]
    assert to == "923012345678"
    assert "Metformin" in text and "500 mg" in text and "8:00 AM" in text and "after food" in text
    assert params == {"name": "Metformin", "dose": "500 mg", "time": "8:00 AM"}
    for minute in ("08:00", "08:01", "08:05", "08:14"):
        sch.tick(at("2026-03-10", minute))
    assert len(s.sent) == 1  # never twice
    row = store._one("SELECT * FROM reminder_dispatch")
    assert row["wa_status"] == "sent" and row["wa_message_id"] == "wamid.1"  # accepted, not "delivered"


def test_restart_does_not_resend(store):
    _setup_med(store)
    s = FakeSender()
    ReminderScheduler(store, sender=s).tick(at("2026-03-10", "08:02"))
    again = ReminderScheduler(PatientStore(store.path), sender=s)  # backend restarted
    assert again.tick(at("2026-03-10", "08:03"))["claimed"] == 0
    assert len(s.sent) == 1


def test_downtime_catch_up_only_within_the_window(store):
    _setup_med(store)
    s = FakeSender()
    w = config.REMINDER_SEND_WINDOW_MINUTES
    ReminderScheduler(store, sender=s).tick(at("2026-03-10", f"08:{w - 1:02d}"))
    assert len(s.sent) == 1
    ReminderScheduler(store, sender=s).tick(at("2026-03-11", f"08:{w + 1:02d}"))
    assert len(s.sent) == 1  # too late: no missed-dose reminder


def test_reminder_window_across_midnight(store):
    _setup_med(store, frequency="once", times=[{"time": "23:55"}])
    s = FakeSender()
    ReminderScheduler(store, sender=s).tick(at("2026-03-11", "00:03"))
    assert len(s.sent) == 1
    assert store._one("SELECT scheduled_date FROM reminder_dispatch")["scheduled_date"] == "2026-03-10"


def test_start_and_end_dates_respected(store):
    _setup_med(store, start_date="2026-03-12", end_date="2026-03-13", frequency="once", times=[{"time": "09:00"}])
    s = FakeSender()
    sch = ReminderScheduler(store, sender=s)
    for d in ("2026-03-11", "2026-03-12", "2026-03-13", "2026-03-14"):
        sch.tick(at(d, "09:00"))
    assert [p["time"] for _, _, p in s.sent] == ["9:00 AM", "9:00 AM"]
    assert [r["scheduled_date"] for r in store._all("SELECT scheduled_date FROM reminder_dispatch ORDER BY id")] == \
           ["2026-03-12", "2026-03-13"]


def test_paused_and_deleted_medicines_send_nothing(store):
    pid, mid = _setup_med(store)
    s = FakeSender()
    sch = ReminderScheduler(store, sender=s)
    store.set_paused(pid, mid, True)
    sch.tick(at("2026-03-10", "08:00"))
    assert s.sent == []
    store.delete_medicine(pid, mid)
    sch.tick(at("2026-03-10", "20:00"))
    assert s.sent == []


def test_resume_does_not_send_times_missed_while_paused(store):
    pid, mid = _setup_med(store)
    store.set_paused(pid, mid, True)
    store.set_paused(pid, mid, False)  # schedule restarts from now (real clock)
    s = FakeSender()
    sch = ReminderScheduler(store, sender=s)
    now = V.now_pk()
    sch.tick(now)
    assert s.sent == []  # nothing in the past is sent on resume


def test_editing_the_schedule_updates_future_reminders(store):
    pid, mid = _setup_med(store)
    s = FakeSender()
    sch = ReminderScheduler(store, sender=s)
    store.update_medicine(pid, mid, V.validate_medicine(_med(start_date="2026-01-01", times=[{"time": "09:30"}, {"time": "21:30"}])))
    store.conn.execute("UPDATE medicines SET schedule_changed_at = '2026-03-10T00:00:00Z'")  # edited that morning
    sch.tick(at("2026-03-10", "08:00"))
    assert s.sent == []  # the old time no longer exists
    sch.tick(at("2026-03-10", "09:30"))
    assert len(s.sent) == 1 and s.sent[0][2]["time"] == "9:30 AM"


def test_new_medicine_never_sends_for_a_time_already_passed(store):
    pid = store.register(V.validate_profile(PROFILE))[0]["id"]
    now = V.now_pk()
    past = (now - timedelta(minutes=3)).strftime("%H:%M")
    store.add_medicine(pid, V.validate_medicine(_med(frequency="once", times=[{"time": past}], start_date=now.date().isoformat())))
    s = FakeSender()
    ReminderScheduler(store, sender=s).tick(now)
    assert s.sent == []


def test_failed_sends_are_retried_then_marked_failed(store, monkeypatch):
    _setup_med(store, frequency="once", times=[{"time": "08:00"}])
    monkeypatch.setattr(config, "REMINDER_RETRY_SECONDS", 0)
    s = FakeSender(fail=10)
    sch = ReminderScheduler(store, sender=s)
    sch.tick(at("2026-03-10", "08:00"))
    row = store._one("SELECT * FROM reminder_dispatch")
    assert row["wa_status"] == "retrying" and row["wa_attempts"] == 1 and "HTTP 500" in row["wa_error"]
    far = datetime.now(PKT) + timedelta(days=1)  # retries are due by wall-clock time
    sch._retry(far)
    sch._retry(far)
    row = store._one("SELECT * FROM reminder_dispatch")
    assert row["wa_status"] == "failed" and row["wa_attempts"] == config.REMINDER_MAX_ATTEMPTS
    sch._retry(far)
    assert store._one("SELECT wa_attempts FROM reminder_dispatch")["wa_attempts"] == config.REMINDER_MAX_ATTEMPTS
    assert s.sent == []


def test_retry_succeeds(store, monkeypatch):
    _setup_med(store, frequency="once", times=[{"time": "08:00"}])
    monkeypatch.setattr(config, "REMINDER_RETRY_SECONDS", 0)
    s = FakeSender(fail=1)
    sch = ReminderScheduler(store, sender=s)
    sch.tick(at("2026-03-10", "08:00"))
    sch._retry(datetime.now(PKT) + timedelta(minutes=5))
    assert len(s.sent) == 1 and store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "sent"


def test_retry_cancelled_when_paused(store, monkeypatch):
    pid, mid = _setup_med(store, frequency="once", times=[{"time": "08:00"}])
    monkeypatch.setattr(config, "REMINDER_RETRY_SECONDS", 0)
    s = FakeSender(fail=1)
    sch = ReminderScheduler(store, sender=s)
    sch.tick(at("2026-03-10", "08:00"))
    store.set_paused(pid, mid, True)
    sch._retry(datetime.now(PKT) + timedelta(minutes=5))
    assert s.sent == [] and store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "cancelled"


def test_sender_exception_is_a_failure_not_a_crash(store):
    _setup_med(store, frequency="once", times=[{"time": "08:00"}])

    def boom(*a):
        raise ConnectionError("network down")
    st = ReminderScheduler(store, sender=boom).tick(at("2026-03-10", "08:00"))
    assert st["failed"] == 1
    assert "network down" in store._one("SELECT wa_error FROM reminder_dispatch")["wa_error"]


def test_delivery_status_only_from_webhook(store):
    _setup_med(store, frequency="once", times=[{"time": "08:00"}])
    sch = ReminderScheduler(store, sender=FakeSender())
    sch.tick(at("2026-03-10", "08:00"))
    assert sch.record_status("wamid.1", "delivered")
    assert store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "delivered"
    sch.record_status("wamid.1", "sent")  # out-of-order callbacks never go backwards
    assert store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "delivered"
    sch.record_status("wamid.1", "read")
    assert store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "read"
    assert not sch.record_status("unknown", "delivered")


def test_webhook_status_callback_updates_reminder(client, store):
    _setup_med(store, frequency="once", times=[{"time": "08:00"}])
    ReminderScheduler(store, sender=FakeSender()).tick(at("2026-03-10", "08:00"))
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "delivered"}]}}]}]}
    r = client.post("/webhook", json=payload)
    assert r.status_code == 200 and r.json()["handled"] == 0  # a receipt is not a patient message
    assert store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "delivered"
    failed = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "failed",
                                                              "errors": [{"code": 131047, "title": "Re-engagement message"}]}]}}]}]}
    client.post("/webhook", json=failed)
    row = store._one("SELECT wa_status, wa_error FROM reminder_dispatch")
    assert row["wa_status"] == "failed" and "131047" in row["wa_error"]


def test_demo_record_gets_in_app_reminders_only(client, store):
    h = {"Authorization": "Bearer " + client.post("/api/demo/session").json()["token"]}
    client.post("/api/me/medicines", headers=h, json=_med(start_date="2026-01-01", frequency="once", times=[{"time": "08:00"}]))
    store.conn.execute("UPDATE medicines SET schedule_changed_at = '2025-12-31T00:00:00Z'")
    s = FakeSender()
    st = ReminderScheduler(store, sender=s).tick(at("2026-03-10", "08:00"))
    assert st["skipped"] == 1 and s.sent == []
    assert store._one("SELECT wa_status FROM reminder_dispatch")["wa_status"] == "skipped"
    assert client.get("/api/me/medicines", headers=h).json()["whatsapp"]["enabled"] is False


def test_whatsapp_reminders_are_only_described_as_connected_with_a_token(client, monkeypatch):
    """The medicines screen must not say reminders go to WhatsApp when the server can't send them."""
    r = client.post("/api/profile", json={"full_name": "Sara Ali", "gender": "Female", "age": "40",
                                          "cnic": "35202-7654321-1", "phone": "0301-7654321"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    monkeypatch.delenv("WA_TOKEN", raising=False)
    wa = client.get("/api/me/medicines", headers=h).json()["whatsapp"]
    assert wa["enabled"] is True and wa["connected"] is False
    monkeypatch.setenv("WA_TOKEN", "test-token")
    assert client.get("/api/me/medicines", headers=h).json()["whatsapp"]["connected"] is True


def test_in_app_reminder_shown_once(client, store):
    h = register(client)
    client.post("/api/me/medicines", headers=h, json=_med(start_date="2026-01-01"))
    store.conn.execute("UPDATE medicines SET schedule_changed_at = '2025-12-31T00:00:00Z'")
    ReminderScheduler(store, sender=FakeSender()).tick(at("2026-03-10", "08:00"))
    due = client.get("/api/me/reminders/due", headers=h).json()["reminders"]
    assert len(due) == 1 and due[0]["medicine_name"] == "Metformin" and due[0]["dose"] == "500 mg" and due[0]["time_12h"] == "8:00 AM"
    other = register(client, cnic="61101-7654321-9")
    assert client.get("/api/me/reminders/due", headers=other).json()["reminders"] == []
    assert client.post(f"/api/me/reminders/{due[0]['id']}/shown", headers=other).status_code == 404
    assert client.post(f"/api/me/reminders/{due[0]['id']}/shown", headers=h).status_code == 200
    assert client.get("/api/me/reminders/due", headers=h).json()["reminders"] == []


def test_reminder_text_is_friendly_and_not_clinical():
    t = reminder_text("Metformin", "500 mg", "20:00", "with")
    assert "8:00 PM" in t and "Metformin" in t and "500 mg" in t and "with food" in t
    assert "as your doctor prescribed" in t
    assert "none" not in reminder_text("X", "1 tablet", "08:00", "none")


# ============================================================================ WhatsApp transport

def test_send_reminder_dry_run_is_not_reported_as_sent(capsys):
    r = whatsapp.send_reminder("923001234567", "hello", {"name": "a", "dose": "b", "time": "c"})
    assert r == {"ok": True, "status": "dry_run", "message_id": None}
    assert "reminder" in capsys.readouterr().out


def test_send_reminder_records_the_api_message_id(monkeypatch):
    monkeypatch.setenv("WA_TOKEN", "t")
    monkeypatch.setenv("WA_PHONE_NUMBER_ID", "123")

    class R:
        status_code = 200

        def json(self):
            return {"messages": [{"id": "wamid.X"}]}
    calls = []
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: calls.append(kw) or R())
    r = whatsapp.send_reminder("923001234567", "hello", {"name": "a", "dose": "b", "time": "c"})
    assert r == {"ok": True, "status": "sent", "message_id": "wamid.X"}
    assert calls[0]["json"]["type"] == "text"
    monkeypatch.setenv("WA_REMINDER_TEMPLATE", "medicine_reminder")
    whatsapp.send_reminder("923001234567", "hello", {"name": "Metformin", "dose": "500 mg", "time": "8:00 AM"})
    tpl = calls[1]["json"]["template"]
    assert tpl["name"] == "medicine_reminder" and [p["text"] for p in tpl["components"][0]["parameters"]] == \
           ["Metformin", "500 mg", "8:00 AM"]


def test_send_reminder_error(monkeypatch):
    monkeypatch.setenv("WA_TOKEN", "t")
    monkeypatch.setenv("WA_PHONE_NUMBER_ID", "123")

    class R:
        status_code = 400
        text = "bad"

        def json(self):
            return {"error": {"code": 131047, "message": "Re-engagement message"}}
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: R())
    r = whatsapp.send_reminder("923001234567", "hello", {})
    assert r["ok"] is False and "131047" in r["error"]


# ============================================================================ migrations & web

def test_migrations_are_recorded_and_idempotent(store):
    from triage_bot.patient.db import MIGRATIONS, migrate
    assert migrate(store.conn) == MIGRATIONS[-1][0]
    rows = store._all("SELECT version FROM schema_migrations")
    assert [r["version"] for r in rows] == [m[0] for m in MIGRATIONS]


def test_web_app_assets(client):
    assert client.get("/static/diacare.js").status_code == 200
    assert client.get("/static/diacare.css").status_code == 200
    assert client.get("/static/shalamar-logo.png").headers["content-type"] == "image/png"
    assert client.get("/static/../app/api.py").status_code == 404


def test_chat_has_speaker_icons_and_no_voice_toggle():
    html = (WEB / "index.html").read_text()
    assert "voicetoggle" not in html and "اردو آواز" not in html
    assert '"Listen to question"' in html and '"Listen to this message"' in html
    # a voice note bubble is only ever created from a speaker tap, never on arrival
    assert html.count("voiceBubble(") == 2  # the definition and the one call inside addSpeaker
    i = html.index("function addSpeaker")
    assert "voiceBubble(note" in html[i:i + 900]
    assert "متن" in html  # the Urdu text button on the voice note is kept
    js = (WEB / "static" / "diacare.js").read_text()
    assert ".play()" not in js and "autoplay" not in js.lower()


def test_welcome_screen_features_and_greeting():
    js = (WEB / "static" / "diacare.js").read_text()
    for name in ("Diabetes Care Guidance", "Track Your Blood Sugar", "Medicine Management", "Set up your profile"):
        assert name in js
    # the greeting is "{first name}, welcome to DiaCare by Shalamar Hospital." with no salutation
    assert "${name}, welcome to DiaCare by Shalamar Hospital." in js
    assert "Assalam" not in js
