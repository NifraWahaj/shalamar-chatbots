"""Patients, access tokens, blood sugar readings and medicines (SQLite).

Every read and write of patient data takes the patient id that the access
token resolved to and filters on it, so one patient can never see or change
another patient's records (an unknown or foreign id is simply "not found").
"""

import hashlib
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from . import directory
from .db import connect, migrate
from .validation import first_name, phone_local, to_mmol


class NotFound(Exception):
    pass


class Conflict(Exception):
    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.field = field


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class PatientStore:
    def __init__(self, path: str):
        self.path = path
        self.conn = connect(path)
        self.lock = threading.RLock()
        migrate(self.conn)

    # ------------------------------------------------------------------ helpers
    def _one(self, sql: str, args=()) -> Optional[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchone()

    def _all(self, sql: str, args=()) -> List[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def _tx(self):
        store = self

        class _T:
            def __enter__(self):
                store.lock.acquire()
                store.conn.execute("BEGIN IMMEDIATE")
                return store.conn

            def __exit__(self, exc_type, exc, tb):
                try:
                    store.conn.execute("ROLLBACK" if exc_type else "COMMIT")
                finally:
                    store.lock.release()
                return False
        return _T()

    # ------------------------------------------------------------------ patients & tokens
    def ensure_demo(self) -> int:
        """Create the fictional demo hospital record once; return its patient id."""
        rec = directory.lookup(directory.DEMO_MRN)
        with self._tx() as c:
            row = c.execute("SELECT id FROM patients WHERE hospital_mrn = ?", (rec["hospital_mrn"],)).fetchone()
            if row:
                return row["id"]
            cur = c.execute(
                "INSERT INTO patients (full_name, gender, age, cnic, phone, source, hospital_mrn, is_demo) "
                "VALUES (?, ?, ?, ?, ?, 'hospital', ?, 1)",
                (rec["full_name"], rec["gender"], rec["age"], rec["cnic"], rec["phone"], rec["hospital_mrn"]))
            return cur.lastrowid

    def create_token(self, patient_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self._tx() as c:
            c.execute("INSERT INTO access_tokens (token_hash, patient_id) VALUES (?, ?)", (_hash(token), patient_id))
        return token

    def patient_for_token(self, token: Optional[str]) -> Optional[sqlite3.Row]:
        if not token or len(token) > 200:
            return None
        with self.lock:
            row = self._one("SELECT p.* FROM access_tokens t JOIN patients p ON p.id = t.patient_id "
                            "WHERE t.token_hash = ?", (_hash(token),))
            if row is not None:
                self.conn.execute("UPDATE access_tokens SET last_used_at = ? WHERE token_hash = ?",
                                  (utc_now(), _hash(token)))
            return row

    def revoke_token(self, token: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM access_tokens WHERE token_hash = ?", (_hash(token),))

    def register(self, profile: Dict[str, Any]) -> Tuple[sqlite3.Row, str]:
        """A new self-registered patient. One profile per CNIC (no duplicates)."""
        try:
            with self._tx() as c:
                if c.execute("SELECT 1 FROM patients WHERE cnic = ?", (profile["cnic"],)).fetchone():
                    raise Conflict(_CNIC_TAKEN, "cnic")
                cur = c.execute("INSERT INTO patients (full_name, gender, age, cnic, phone, source) "
                                "VALUES (?, ?, ?, ?, ?, 'self')",
                                (profile["full_name"], profile["gender"], profile["age"], profile["cnic"],
                                 profile["phone"]))
                pid = cur.lastrowid
        except sqlite3.IntegrityError:
            raise Conflict(_CNIC_TAKEN, "cnic")
        return self.patient(pid), self.create_token(pid)

    def update_profile(self, patient_id: int, profile: Dict[str, Any]) -> sqlite3.Row:
        try:
            with self._tx() as c:
                other = c.execute("SELECT id FROM patients WHERE cnic = ? AND id != ?",
                                  (profile["cnic"], patient_id)).fetchone()
                if other:
                    raise Conflict(_CNIC_TAKEN, "cnic")
                c.execute("UPDATE patients SET full_name = ?, gender = ?, age = ?, cnic = ?, phone = ?, "
                          "updated_at = ? WHERE id = ?",
                          (profile["full_name"], profile["gender"], profile["age"], profile["cnic"],
                           profile["phone"], utc_now(), patient_id))
        except sqlite3.IntegrityError:
            raise Conflict(_CNIC_TAKEN, "cnic")
        return self.patient(patient_id)

    def patient(self, patient_id: int) -> sqlite3.Row:
        row = self._one("SELECT * FROM patients WHERE id = ?", (patient_id,))
        if row is None:
            raise NotFound()
        return row

    @staticmethod
    def profile_dict(p: sqlite3.Row) -> dict:
        return {"full_name": p["full_name"], "first_name": first_name(p["full_name"]), "gender": p["gender"],
                "age": p["age"], "cnic": p["cnic"], "phone": phone_local(p["phone"]),
                "source": p["source"], "is_demo": bool(p["is_demo"]),
                "registered_with_hospital": p["hospital_mrn"] is not None,
                "updated_at": p["updated_at"]}

    # ------------------------------------------------------------------ readings
    @staticmethod
    def reading_dict(r: sqlite3.Row) -> dict:
        return {"id": r["id"], "date": r["reading_date"], "time": r["reading_time"], "value": r["value"],
                "unit": r["unit"], "value_mg_dl": r["value_mg_dl"], "value_mmol": to_mmol(r["value_mg_dl"]),
                "category": r["category"], "notes": r["notes"], "updated_at": r["updated_at"]}

    def list_readings(self, patient_id: int, date_from: Optional[str] = None, date_to: Optional[str] = None,
                      categories: Optional[List[str]] = None) -> List[dict]:
        sql, args = "SELECT * FROM glucose_readings WHERE patient_id = ?", [patient_id]
        if date_from:
            sql += " AND reading_date >= ?"
            args.append(date_from)
        if date_to:
            sql += " AND reading_date <= ?"
            args.append(date_to)
        if categories:
            sql += f" AND category IN ({','.join('?' * len(categories))})"
            args.extend(categories)
        sql += " ORDER BY reading_date DESC, reading_time DESC, id DESC"
        return [self.reading_dict(r) for r in self._all(sql, args)]

    def get_reading(self, patient_id: int, reading_id: int) -> dict:
        r = self._one("SELECT * FROM glucose_readings WHERE id = ? AND patient_id = ?", (reading_id, patient_id))
        if r is None:
            raise NotFound()
        return self.reading_dict(r)

    def _same_reading(self, c, patient_id: int, v: dict, exclude: Optional[int] = None):
        sql = ("SELECT id FROM glucose_readings WHERE patient_id = ? AND reading_date = ? AND reading_time = ? "
               "AND value = ? AND unit = ? AND category = ?")
        args = [patient_id, v["reading_date"], v["reading_time"], v["value"], v["unit"], v["category"]]
        if exclude is not None:
            sql += " AND id != ?"
            args.append(exclude)
        return c.execute(sql, args).fetchone()

    def add_reading(self, patient_id: int, v: dict) -> Tuple[dict, bool]:
        """Returns (reading, created). A repeated submit of the same form returns the saved reading."""
        with self._tx() as c:
            if v.get("client_id"):
                row = c.execute("SELECT id FROM glucose_readings WHERE patient_id = ? AND client_id = ?",
                                (patient_id, v["client_id"])).fetchone()
                if row:
                    return self.get_reading(patient_id, row["id"]), False
            if self._same_reading(c, patient_id, v):
                raise Conflict("This reading is already saved (same date, time, value and category).", "value")
            cur = c.execute(
                "INSERT INTO glucose_readings (patient_id, client_id, reading_date, reading_time, value, unit, "
                "value_mg_dl, category, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (patient_id, v.get("client_id"), v["reading_date"], v["reading_time"], v["value"], v["unit"],
                 v["value_mg_dl"], v["category"], v["notes"]))
            rid = cur.lastrowid
        return self.get_reading(patient_id, rid), True

    def update_reading(self, patient_id: int, reading_id: int, v: dict) -> dict:
        with self._tx() as c:
            if not c.execute("SELECT 1 FROM glucose_readings WHERE id = ? AND patient_id = ?",
                             (reading_id, patient_id)).fetchone():
                raise NotFound()
            if self._same_reading(c, patient_id, v, exclude=reading_id):
                raise Conflict("Another saved reading already has this date, time, value and category.", "value")
            c.execute("UPDATE glucose_readings SET reading_date = ?, reading_time = ?, value = ?, unit = ?, "
                      "value_mg_dl = ?, category = ?, notes = ?, updated_at = ? WHERE id = ? AND patient_id = ?",
                      (v["reading_date"], v["reading_time"], v["value"], v["unit"], v["value_mg_dl"],
                       v["category"], v["notes"], utc_now(), reading_id, patient_id))
        return self.get_reading(patient_id, reading_id)

    def delete_reading(self, patient_id: int, reading_id: int) -> None:
        with self._tx() as c:
            cur = c.execute("DELETE FROM glucose_readings WHERE id = ? AND patient_id = ?", (reading_id, patient_id))
            if cur.rowcount == 0:
                raise NotFound()

    # ------------------------------------------------------------------ medicines
    def _times(self, medicine_id: int) -> List[dict]:
        return [{"time": t["time"], "label": t["label"]} for t in
                self._all("SELECT time, label FROM medicine_times WHERE medicine_id = ? ORDER BY position",
                          (medicine_id,))]

    def medicine_dict(self, m: sqlite3.Row) -> dict:
        return {"id": m["id"], "name": m["name"], "dose": m["dose"], "frequency": m["frequency"],
                "meal_relation": m["meal_relation"], "start_date": m["start_date"], "end_date": m["end_date"],
                "paused": bool(m["paused"]), "times": self._times(m["id"]), "updated_at": m["updated_at"]}

    def list_medicines(self, patient_id: int) -> List[dict]:
        return [self.medicine_dict(m) for m in
                self._all("SELECT * FROM medicines WHERE patient_id = ? ORDER BY paused, name COLLATE NOCASE, id",
                          (patient_id,))]

    def get_medicine(self, patient_id: int, medicine_id: int) -> dict:
        m = self._one("SELECT * FROM medicines WHERE id = ? AND patient_id = ?", (medicine_id, patient_id))
        if m is None:
            raise NotFound()
        return self.medicine_dict(m)

    def add_medicine(self, patient_id: int, v: dict) -> Tuple[dict, bool]:
        with self._tx() as c:
            if v.get("client_id"):
                row = c.execute("SELECT id FROM medicines WHERE patient_id = ? AND client_id = ?",
                                (patient_id, v["client_id"])).fetchone()
                if row:
                    return self.get_medicine(patient_id, row["id"]), False
            cur = c.execute(
                "INSERT INTO medicines (patient_id, client_id, name, dose, frequency, meal_relation, start_date, "
                "end_date, schedule_changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (patient_id, v.get("client_id"), v["name"], v["dose"], v["frequency"], v["meal_relation"],
                 v["start_date"], v["end_date"], utc_now()))
            mid = cur.lastrowid
            self._write_times(c, mid, v["times"])
        return self.get_medicine(patient_id, mid), True

    @staticmethod
    def _write_times(c, medicine_id: int, times: List[dict]) -> None:
        c.execute("DELETE FROM medicine_times WHERE medicine_id = ?", (medicine_id,))
        for i, t in enumerate(times):
            c.execute("INSERT INTO medicine_times (medicine_id, position, time, label) VALUES (?, ?, ?, ?)",
                      (medicine_id, i, t["time"], t["label"]))

    def update_medicine(self, patient_id: int, medicine_id: int, v: dict) -> dict:
        """Replaces the schedule. Future reminders follow the new times from now on."""
        with self._tx() as c:
            if not c.execute("SELECT 1 FROM medicines WHERE id = ? AND patient_id = ?",
                             (medicine_id, patient_id)).fetchone():
                raise NotFound()
            c.execute("UPDATE medicines SET name = ?, dose = ?, frequency = ?, meal_relation = ?, start_date = ?, "
                      "end_date = ?, schedule_changed_at = ?, updated_at = ? WHERE id = ? AND patient_id = ?",
                      (v["name"], v["dose"], v["frequency"], v["meal_relation"], v["start_date"], v["end_date"],
                       utc_now(), utc_now(), medicine_id, patient_id))
            self._write_times(c, medicine_id, v["times"])
        return self.get_medicine(patient_id, medicine_id)

    def set_paused(self, patient_id: int, medicine_id: int, paused: bool) -> dict:
        with self._tx() as c:
            # resuming restarts the schedule from now: times that passed while paused are not sent
            cur = c.execute("UPDATE medicines SET paused = ?, schedule_changed_at = ?, updated_at = ? "
                            "WHERE id = ? AND patient_id = ?",
                            (1 if paused else 0, utc_now(), utc_now(), medicine_id, patient_id))
            if cur.rowcount == 0:
                raise NotFound()
        return self.get_medicine(patient_id, medicine_id)

    def delete_medicine(self, patient_id: int, medicine_id: int) -> None:
        with self._tx() as c:
            cur = c.execute("DELETE FROM medicines WHERE id = ? AND patient_id = ?", (medicine_id, patient_id))
            if cur.rowcount == 0:
                raise NotFound()

    # ------------------------------------------------------------------ in-app reminders
    def app_reminders(self, patient_id: int, since_utc: str) -> List[dict]:
        """Reminders the scheduler has sent recently that the open app has not shown yet."""
        rows = self._all("SELECT id, medicine_id, scheduled_date, scheduled_time, medicine_name, dose, message "
                         "FROM reminder_dispatch WHERE patient_id = ? AND app_shown_at IS NULL AND created_at >= ? "
                         "ORDER BY scheduled_date, scheduled_time, id", (patient_id, since_utc))
        return [dict(r) for r in rows]

    def mark_app_shown(self, patient_id: int, dispatch_id: int) -> None:
        with self._tx() as c:
            cur = c.execute("UPDATE reminder_dispatch SET app_shown_at = ? WHERE id = ? AND patient_id = ? "
                            "AND app_shown_at IS NULL", (utc_now(), dispatch_id, patient_id))
            if cur.rowcount == 0 and not c.execute("SELECT 1 FROM reminder_dispatch WHERE id = ? AND patient_id = ?",
                                                   (dispatch_id, patient_id)).fetchone():
                raise NotFound()


_CNIC_TAKEN = ("A DiaCare profile with this CNIC already exists. If it is yours, please contact Shalamar "
               "Hospital reception to link this device to it.")
