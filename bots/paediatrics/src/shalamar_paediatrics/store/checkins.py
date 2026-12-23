"""Check-ins after a result (bots/paediatrics/src/shalamar_paediatrics/checkins.py)."""

from __future__ import annotations

import json
import uuid

from shalamar.store.base import _now
from shalamar_paediatrics.store.base import Part


class Checkins(Part):
    def add_checkin(self, assessment_id, channel, sender_id, child_id, due_at, questions) -> str:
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

    def _checkin(self, r) -> dict:
        d = dict(r)
        d["questions"], d["answers"] = json.loads(d["questions"]), json.loads(d["answers"] or "{}")
        return d

    def get_checkin(self, checkin_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM checkin WHERE id=?", (checkin_id,)).fetchone()
        return self._checkin(r) if r else None

    def due_checkins(self, channel: str, now: str) -> list[dict]:
        rows = self.db.execute(
            """SELECT * FROM checkin WHERE channel=? AND status='scheduled'
                                  AND due_at<=? ORDER BY due_at""",
            (channel, now),
        ).fetchall()
        return [self._checkin(r) for r in rows]

    def checkins_for(self, assessment_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM checkin WHERE assessment_id=? ORDER BY created_at", (assessment_id,)
        ).fetchall()
        return [self._checkin(r) for r in rows]

    def update_checkin(self, checkin_id: str, **fields) -> None:
        allowed = {"status", "due_at", "sent_at", "answered_at", "answers", "outcome", "note"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        if "answers" in fields:
            fields["answers"] = json.dumps(fields["answers"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE checkin SET {cols} WHERE id=?", (*fields.values(), checkin_id))
        self.db.commit()

    def stale_checkins(self, before: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM checkin WHERE status='sent' AND sent_at<=?", (before,)).fetchall()
        return [self._checkin(r) for r in rows]
