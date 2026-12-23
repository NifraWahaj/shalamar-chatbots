"""Medicine follow-up: courses and the reminders sent for them (bots/paediatrics/src/shalamar_paediatrics/medicine.py)."""

from __future__ import annotations

import json

from shalamar.store.base import _written
from shalamar_paediatrics.store.base import Part


class Medicine(Part):
    def add_medicine_course(self, course: dict, prompts: list[dict]) -> dict:
        cols = list(course)
        self.db.execute(
            f"INSERT INTO medicine_course ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(course.values()),
        )
        self.db.executemany(
            """INSERT INTO medicine_prompt (id, course_id, kind, day, dose_time, due_at)
               VALUES (:id, :course_id, :kind, :day, :dose_time, :due_at)""",
            prompts,
        )
        self.db.commit()
        return _written(self.medicine_course(course["id"]))

    def medicine_course(self, course_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM medicine_course WHERE id=?", (course_id,)).fetchone()
        return {**dict(r), "times": json.loads(r["times"])} if r else None

    def medicine_courses(self, assessment_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM medicine_course WHERE assessment_id=? ORDER BY created_at", (assessment_id,)
        ).fetchall()
        return [{**dict(r), "times": json.loads(r["times"])} for r in rows]

    def update_medicine_course(self, course_id: str, **fields) -> None:
        allowed = {"status", "stopped_by", "stopped_at"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if fields:
            self.db.execute(
                f"UPDATE medicine_course SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                (*fields.values(), course_id),
            )
            self.db.commit()

    def medicine_prompt(self, prompt_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM medicine_prompt WHERE id=?", (prompt_id,)).fetchone()
        return dict(r) if r else None

    def medicine_prompts(self, course_id: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM medicine_prompt WHERE course_id=? ORDER BY due_at, kind", (course_id,)
            )
        ]

    def add_medicine_prompt(self, prompt: dict) -> None:
        cols = list(prompt)
        self.db.execute(
            f"INSERT INTO medicine_prompt ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(prompt.values()),
        )
        self.db.commit()

    def update_medicine_prompt(self, prompt_id: str, **fields) -> None:
        allowed = {"status", "answer", "note", "sent_at", "answered_at"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if fields:
            self.db.execute(
                f"UPDATE medicine_prompt SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                (*fields.values(), prompt_id),
            )
            self.db.commit()

    def withdraw_numbers(self, numbers: list[str], note: str) -> None:
        """A family withdrawn from the study: its check-ins and medicine messages still waiting
        are cancelled."""
        marks = ",".join("?" * len(numbers)) or "''"
        self.db.execute(
            f"UPDATE checkin SET status='cancelled', note=? WHERE status='scheduled' AND sender_id IN ({marks})",
            (note, *numbers),
        )
        self.db.execute(
            f"""UPDATE medicine_prompt SET status='skipped', note=? WHERE status='scheduled'
                 AND course_id IN (SELECT id FROM medicine_course WHERE sender_id IN ({marks}))""",
            (note, *numbers),
        )
        self.db.commit()

    def skip_medicine_prompts(self, course_id: str, note: str) -> int:
        """Every message of a course still waiting to go out is withdrawn."""
        cur = self.db.execute(
            "UPDATE medicine_prompt SET status='skipped', note=? WHERE course_id=? AND status='scheduled'",
            (note, course_id),
        )
        self.db.commit()
        return cur.rowcount

    def due_medicine_prompts(self, channel: str, now: str) -> list[dict]:
        """Messages due on this channel, oldest first, with their course."""
        rows = self.db.execute(
            """SELECT p.id FROM medicine_prompt p JOIN medicine_course c ON c.id = p.course_id
                WHERE p.status='scheduled' AND p.due_at<=? AND c.channel=? ORDER BY p.due_at""",
            (now, channel),
        ).fetchall()
        return [_written(self.medicine_prompt(r["id"])) for r in rows]

    def open_medicine_prompts(self, channel: str, sender_id: str, since: str) -> list[dict]:
        """Messages sent to this number and not yet answered, newest first."""
        rows = self.db.execute(
            """SELECT p.id FROM medicine_prompt p JOIN medicine_course c ON c.id = p.course_id
                WHERE p.status='sent' AND c.channel=? AND c.sender_id=? AND p.sent_at>=?
                ORDER BY p.sent_at DESC, p.rowid DESC""",
            (channel, sender_id, since),
        ).fetchall()
        return [_written(self.medicine_prompt(r["id"])) for r in rows]
