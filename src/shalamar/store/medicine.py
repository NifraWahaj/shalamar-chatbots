"""Medicine reminders of every chatbot: the courses, and each message sent or waiting to be sent for
them (src/shalamar/medicine.py)."""

from __future__ import annotations

import json

from shalamar.store.base import Connection


class Medicine(Connection):
    def add_reminder_course(self, course: dict, messages: list[dict]) -> None:
        cols = list(course)
        self.db.execute(
            f"INSERT INTO reminder_course ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(course.values()),
        )
        self.db.executemany(
            """INSERT INTO reminder_message (id, course_id, kind, day, dose_time, due_at)
               VALUES (:id, :course_id, :kind, :day, :dose_time, :due_at)""",
            [{**m, "course_id": course["id"]} for m in messages],
        )
        self.db.commit()

    def reminder_course(self, course_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM reminder_course WHERE id=?", (course_id,)).fetchone()
        return _course(r) if r else None

    def reminder_courses(self, programme: str, case_ref: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM reminder_course WHERE programme=? AND case_ref=? ORDER BY created_at, rowid",
            (programme, case_ref),
        )
        return [_course(r) for r in rows]

    def end_reminder_course(self, course_id: str, *, by: str, at: str, note: str) -> None:
        """A course stopped before its end: nothing of it still waiting is sent (`note`: why)."""
        self.db.execute(
            "UPDATE reminder_course SET status='stopped', stopped_by=?, stopped_at=? WHERE id=?", (by, at, course_id)
        )
        self.db.execute(
            "UPDATE reminder_message SET status='skipped', note=? WHERE course_id=? AND status='scheduled'",
            (note, course_id),
        )
        self.db.commit()

    def finish_reminder_courses(self, programme: str, channel: str) -> None:
        """Every active course with no message still waiting has finished."""
        self.db.execute(
            """UPDATE reminder_course SET status='finished' WHERE status='active' AND programme=? AND channel=?
                 AND NOT EXISTS (SELECT 1 FROM reminder_message m
                                  WHERE m.course_id = reminder_course.id AND m.status='scheduled')""",
            (programme, channel),
        )
        self.db.commit()

    def cancel_reminders(self, programme: str, numbers: list[str], note: str) -> None:
        """A family withdrawn from a programme's study: its messages still waiting are not sent."""
        marks = ",".join("?" * len(numbers)) or "''"
        self.db.execute(
            f"""UPDATE reminder_message SET status='skipped', note=? WHERE status='scheduled' AND course_id IN
                  (SELECT id FROM reminder_course WHERE programme=? AND sender_id IN ({marks}))""",
            (note, programme, *numbers),
        )
        self.db.commit()

    def reminder_message(self, message_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM reminder_message WHERE id=?", (message_id,)).fetchone()
        return dict(r) if r else None

    def reminder_messages(self, course_id: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM reminder_message WHERE course_id=? ORDER BY due_at, kind", (course_id,))
        return [dict(r) for r in rows]

    def add_reminder_message(self, message: dict) -> None:
        cols = list(message)
        self.db.execute(
            f"INSERT INTO reminder_message ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(message.values()),
        )
        self.db.commit()

    def update_reminder_message(self, message_id: str, **fields: str) -> None:
        allowed = {"status", "answer", "note", "sent_at", "answered_at"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if fields:
            self.db.execute(
                f"UPDATE reminder_message SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                (*fields.values(), message_id),
            )
            self.db.commit()

    def due_reminder_messages(self, programme: str, channel: str, now: str) -> list[dict]:
        """This programme's messages due on this channel, oldest first: each one's id and number."""
        rows = self.db.execute(
            """SELECT m.id, c.sender_id FROM reminder_message m JOIN reminder_course c ON c.id = m.course_id
                WHERE m.status='scheduled' AND m.due_at<=? AND c.programme=? AND c.channel=? ORDER BY m.due_at""",
            (now, programme, channel),
        )
        return [dict(r) for r in rows.fetchall()]

    def open_reminder_messages(self, channel: str, sender_id: str, since: str) -> list[dict]:
        """Messages sent to this number and not yet answered, newest first, each with its programme."""
        rows = self.db.execute(
            """SELECT m.*, c.programme FROM reminder_message m JOIN reminder_course c ON c.id = m.course_id
                WHERE m.status='sent' AND c.channel=? AND c.sender_id=? AND m.sent_at>=?
                ORDER BY m.sent_at DESC, m.rowid DESC""",
            (channel, sender_id, since),
        )
        return [dict(r) for r in rows]


def _course(r) -> dict:
    return {**dict(r), "times": json.loads(r["times"])}
