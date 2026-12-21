"""Backend scheduler for medicine reminders (Pakistan Standard Time).

A background thread in the API process calls tick() every
config.REMINDER_TICK_SECONDS. Nothing depends on a browser being open.

tick(now):
  1. For every medicine that is active (not paused, today within its start and
     end dates), for every reminder time, the reminder is due when its time
     has come and is no more than REMINDER_SEND_WINDOW_MINUTES old. Times
     before the last schedule change / resume are skipped, so editing or
     resuming never sends a reminder for a time that has already passed.
  2. A due reminder is claimed with INSERT OR IGNORE on the UNIQUE key
     (medicine, date, time). Only the tick that inserted the row sends it, so
     repeated ticks, several workers and restarts never send it twice.
  3. It is sent on WhatsApp (to the profile's mobile number) and shown in the
     app the next time the open app polls. The WhatsApp result is recorded
     honestly: "sent" means the API accepted it; "delivered" / "read" are set
     only by WhatsApp status webhooks; failures are retried a few times, then
     marked "failed".

Pausing or deleting a medicine stops future reminders at once, because every
tick reads the current schedule. A retry is cancelled if the medicine was
paused or deleted in the meantime.

Not implemented on purpose (out of scope): snooze, missed-dose reminders,
"upcoming" notices, dose confirmation, a reminder history for the patient.
"""

import logging
import threading
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Callable, Dict, Optional

from .. import config
from .store import PatientStore, utc_now
from .validation import MEAL_RELATIONS, PKT, now_pk, time_12h

_LOG = logging.getLogger("diacare.reminders")
_MEAL = {k: v.lower() for k, v in MEAL_RELATIONS if k != "none"}
_STATUS_RANK = {"sent": 1, "delivered": 2, "read": 3}


def reminder_text(name: str, dose: str, hhmm: str, meal: Optional[str]) -> str:
    meal_part = f", {_MEAL[meal]}" if meal in _MEAL else ""
    return (f"💊 Medicine reminder - {time_12h(hhmm)}\n\n"
            f"It's time for your *{name}* ({dose}){meal_part}.\n\n"
            "Please take it as your doctor prescribed. - DiaCare, Shalamar Hospital")


def _utc(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wa_id(phone_e164: str) -> str:
    return phone_e164.lstrip("+")


class ReminderScheduler:
    def __init__(self, store: PatientStore, sender: Optional[Callable[..., Dict]] = None,
                 clock: Callable[[], datetime] = now_pk):
        self.store = store
        self.sender = sender
        self.clock = clock
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ one pass
    def tick(self, now: Optional[datetime] = None) -> Dict[str, int]:
        now = (now or self.clock()).astimezone(PKT)
        stats = {"due": 0, "claimed": 0, "sent": 0, "failed": 0, "skipped": 0, "retried": 0}
        window = timedelta(minutes=config.REMINDER_SEND_WINDOW_MINUTES)
        earliest = now - window
        days = sorted({earliest.date(), now.date()})
        claimed = []
        for d in days:
            ds = d.isoformat()
            rows = self.store._all(
                "SELECT m.id AS medicine_id, m.patient_id, m.name, m.dose, m.meal_relation, m.schedule_changed_at, "
                "t.time, p.phone, p.is_demo FROM medicines m JOIN medicine_times t ON t.medicine_id = m.id "
                "JOIN patients p ON p.id = m.patient_id WHERE m.paused = 0 AND m.start_date <= ? "
                "AND (m.end_date IS NULL OR m.end_date >= ?)", (ds, ds))
            for r in rows:
                due = datetime.combine(d, dtime.fromisoformat(r["time"]), tzinfo=PKT)
                if not (earliest <= due <= now) or due < _utc(r["schedule_changed_at"]):
                    continue
                stats["due"] += 1
                message = reminder_text(r["name"], r["dose"], r["time"], r["meal_relation"])
                skip = "demo record: in-app only" if r["is_demo"] else None
                with self.store._tx() as c:
                    cur = c.execute(
                        "INSERT OR IGNORE INTO reminder_dispatch (medicine_id, patient_id, scheduled_date, "
                        "scheduled_time, medicine_name, dose, message, wa_status, wa_error) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (r["medicine_id"], r["patient_id"], ds, r["time"], r["name"], r["dose"], message,
                         "skipped" if skip else "sending", skip))
                    if cur.rowcount != 1:
                        continue
                    did = cur.lastrowid
                stats["claimed"] += 1
                if skip:
                    stats["skipped"] += 1
                else:
                    claimed.append((did, r["phone"], message, r))
        for did, phone, message, r in claimed:
            ok = self._send(did, phone, message, r["name"], r["dose"], r["time"])
            stats["sent" if ok else "failed"] += 1
        stats["retried"] = self._retry(now)
        return stats

    def _send(self, dispatch_id: int, phone: str, message: str, name: str, dose: str, hhmm: str) -> bool:
        try:
            if self.sender is None:
                from ..app import whatsapp
                sender = whatsapp.send_reminder
            else:
                sender = self.sender
            res = sender(wa_id(phone), message, {"name": name, "dose": dose, "time": time_12h(hhmm)})
        except Exception as e:  # network errors etc.
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        with self.store._tx() as c:
            if res.get("ok"):
                c.execute("UPDATE reminder_dispatch SET wa_status = ?, wa_message_id = ?, wa_attempts = wa_attempts + 1, "
                          "wa_error = NULL, wa_next_attempt_at = NULL, wa_status_at = ? WHERE id = ?",
                          (res.get("status", "sent"), res.get("message_id"), utc_now(), dispatch_id))
                return True
            row = c.execute("SELECT wa_attempts FROM reminder_dispatch WHERE id = ?", (dispatch_id,)).fetchone()
            attempts = (row["wa_attempts"] if row else 0) + 1
            final = attempts >= config.REMINDER_MAX_ATTEMPTS
            nxt = None if final else _iso(datetime.now(timezone.utc) + timedelta(seconds=config.REMINDER_RETRY_SECONDS))
            c.execute("UPDATE reminder_dispatch SET wa_status = ?, wa_attempts = ?, wa_error = ?, wa_next_attempt_at = ?, "
                      "wa_status_at = ? WHERE id = ?",
                      ("failed" if final else "retrying", attempts, str(res.get("error"))[:500], nxt, utc_now(),
                       dispatch_id))
        _LOG.warning("reminder %s not sent (attempt %s): %s", dispatch_id, attempts, res.get("error"))
        return False

    def _retry(self, now: datetime) -> int:
        rows = self.store._all(
            "SELECT d.id, d.message, d.medicine_name, d.dose, d.scheduled_time, d.medicine_id, m.paused, p.phone "
            "FROM reminder_dispatch d LEFT JOIN medicines m ON m.id = d.medicine_id "
            "LEFT JOIN patients p ON p.id = d.patient_id "
            "WHERE d.wa_status = 'retrying' AND d.wa_next_attempt_at <= ?", (_iso(now),))
        n = 0
        for r in rows:
            with self.store._tx() as c:
                if r["paused"] is None or r["paused"]:
                    c.execute("UPDATE reminder_dispatch SET wa_status = 'cancelled', wa_error = "
                              "'medicine paused or deleted before retry', wa_status_at = ? WHERE id = ?",
                              (utc_now(), r["id"]))
                    continue
                # claim the retry so a parallel tick does not send it too
                cur = c.execute("UPDATE reminder_dispatch SET wa_status = 'sending' WHERE id = ? "
                                "AND wa_status = 'retrying'", (r["id"],))
                if cur.rowcount != 1:
                    continue
            self._send(r["id"], r["phone"], r["message"], r["medicine_name"], r["dose"], r["scheduled_time"])
            n += 1
        return n

    # ------------------------------------------------------------------ WhatsApp status webhooks
    def record_status(self, message_id: str, status: str, error: Optional[str] = None) -> bool:
        """Apply a WhatsApp status callback (sent / delivered / read / failed) to a reminder."""
        if not message_id:
            return False
        with self.store._tx() as c:
            row = c.execute("SELECT id, wa_status FROM reminder_dispatch WHERE wa_message_id = ?",
                            (message_id,)).fetchone()
            if row is None:
                return False
            if status == "failed":
                c.execute("UPDATE reminder_dispatch SET wa_status = 'failed', wa_error = ?, wa_status_at = ? "
                          "WHERE id = ?", ((error or "failed (status webhook)")[:500], utc_now(), row["id"]))
            elif _STATUS_RANK.get(status, 0) > _STATUS_RANK.get(row["wa_status"], 0):
                c.execute("UPDATE reminder_dispatch SET wa_status = ?, wa_status_at = ? WHERE id = ?",
                          (status, utc_now(), row["id"]))
        return True

    # ------------------------------------------------------------------ thread
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="diacare-reminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                stats = self.tick()
                if stats["claimed"] or stats["retried"]:
                    _LOG.info("reminders: %s", stats)
            except Exception:
                _LOG.exception("reminder tick failed")
            self._stop.wait(config.REMINDER_TICK_SECONDS)
