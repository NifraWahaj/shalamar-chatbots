"""Check-ins after a result (bots/paediatrics/src/shalamar_paediatrics/follow_up/checkins.py)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from shalamar.store.base import _now
from shalamar_paediatrics.store.base import Part


class Checkins(Part):
    def add_checkin(
        self,
        assessment_id: str,
        channel: str,
        sender_id: str,
        child_id: str,
        due_at: str,
        questions: list[dict[str, Any]],
    ) -> str:
        cid = uuid.uuid4().hex
        # A newer outcome for the same child replaces any check-in still waiting.
        self.db.execute(
            """UPDATE checkin SET status='cancelled', note='replaced by a newer outcome'
                           WHERE child_id=? AND status='scheduled'""",
            (child_id,),
        )
        self.db.execute(
            """INSERT INTO checkin (id, assessment_id, channel, sender_id, child_id, due_at,
                                    questions, created_at) VALUES (?,?,?,?,?,?,?,?)""",
            (cid, assessment_id, channel, sender_id, child_id, due_at, json.dumps(questions), _now()),
        )
        self.db.commit()
        return cid

    def _checkin(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["questions"], d["answers"] = json.loads(d["questions"]), json.loads(d["answers"] or "{}")
        return d

    def get_checkin(self, checkin_id: str) -> dict[str, Any] | None:
        r = self.db.execute("SELECT * FROM checkin WHERE id=?", (checkin_id,)).fetchone()
        return self._checkin(r) if r else None

    def due_checkins(self, channel: str, now: str) -> list[dict[str, Any]]:
        rows = self.db.execute(
            """SELECT * FROM checkin WHERE channel=? AND status='scheduled'
                                  AND due_at<=? ORDER BY due_at""",
            (channel, now),
        ).fetchall()
        return [self._checkin(r) for r in rows]

    def checkins_for(self, assessment_id: str) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT * FROM checkin WHERE assessment_id=? ORDER BY created_at", (assessment_id,)
        ).fetchall()
        return [self._checkin(r) for r in rows]

    def update_checkin(self, checkin_id: str, **fields: Any) -> None:
        allowed = {"status", "due_at", "sent_at", "answered_at", "answers", "outcome", "note"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        if "answers" in fields:
            fields["answers"] = json.dumps(fields["answers"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE checkin SET {cols} WHERE id=?", (*fields.values(), checkin_id))
        self.db.commit()

    def move_checkin(self, assessment_id: str, due_at: datetime, note: str, *, before: datetime) -> bool:
        """This check's waiting check-in, if due before then, moved to a later time; whether one was."""
        later, sooner = (t.astimezone(UTC).isoformat(timespec="seconds") for t in (due_at, before))
        moved = self.db.execute(
            "UPDATE checkin SET due_at=?, note=? WHERE assessment_id=? AND status='scheduled' AND due_at<?",
            (later, note, assessment_id, sooner),
        ).rowcount
        self.db.commit()
        return moved > 0

    def withdraw_numbers(self, numbers: list[str], note: str) -> None:
        """A family withdrawn from the study: its check-ins still waiting are cancelled."""
        marks = ",".join("?" * len(numbers)) or "''"
        self.db.execute(
            f"UPDATE checkin SET status='cancelled', note=? WHERE status='scheduled' AND sender_id IN ({marks})",
            (note, *numbers),
        )
        self.db.commit()

    def cancel_checkins(self, child_id: str, note: str) -> None:
        """Cancel the check-ins still waiting for this child."""
        self.db.execute(
            "UPDATE checkin SET status='cancelled', note=? WHERE child_id=? AND status='scheduled'", (note, child_id)
        )
        self.db.commit()

    def checkin_unanswered(self, checkin_id: str, note: str) -> bool:
        """A check-in still waiting for its answer closed without one; False if the family has
        answered, or it was cancelled, since it was looked up."""
        closed = self.db.execute(
            "UPDATE checkin SET status='unanswered', note=? WHERE id=? AND status='sent'", (note, checkin_id)
        ).rowcount
        self.db.commit()
        return closed > 0

    def stale_checkins(self, before: str) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM checkin WHERE status='sent' AND sent_at<=?", (before,)).fetchall()
        return [self._checkin(r) for r in rows]
