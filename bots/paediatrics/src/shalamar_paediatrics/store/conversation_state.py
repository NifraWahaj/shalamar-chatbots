"""Where each family's conversation with the paediatric chatbot is: the child, the check, the stage
and the question waiting."""

from __future__ import annotations

import json
import sqlite3
from typing import Unpack

from shalamar.store.base import _now
from shalamar_paediatrics.store.base import Part, Place


class ConversationState(Part):
    def get_conversation(self, channel: str, sender_id: str) -> Place | None:
        r = self.db.execute(
            "SELECT * FROM conversation WHERE channel=? AND sender_id=?",
            (channel, sender_id),
        ).fetchone()
        if not r:
            return None
        return {
            "child_id": r["child_id"],
            "assessment_id": r["assessment_id"],
            "stage": r["stage"],
            "pending": r["pending"],
            "retried": set(json.loads(r["retried"])),
            "intros": set(json.loads(r["intros"])),
            "paused_stage": r["paused_stage"],
            "pending_change": json.loads(r["pending_change"]) if r["pending_change"] else None,
            "updated_at": r["updated_at"],
        }

    def save_conversation(self, channel: str, sender_id: str, **changes: Unpack[Place]) -> None:
        current: Place = self.get_conversation(channel, sender_id) or {
            "child_id": None,
            "assessment_id": None,
            "stage": "identify",
            "pending": None,
            "retried": set(),
            "intros": set(),
            "paused_stage": None,
            "pending_change": None,
        }
        current.update(changes)
        self.db.execute(
            """INSERT INTO conversation
                 (channel, sender_id, child_id, assessment_id, stage, pending, retried, intros, paused_stage, pending_change, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(channel, sender_id) DO UPDATE SET
                 child_id=excluded.child_id, assessment_id=excluded.assessment_id,
                 stage=excluded.stage, pending=excluded.pending,
                 retried=excluded.retried, intros=excluded.intros,
                 paused_stage=excluded.paused_stage, pending_change=excluded.pending_change,
                 updated_at=excluded.updated_at""",
            (
                channel,
                sender_id,
                current["child_id"],
                current["assessment_id"],
                current["stage"],
                current["pending"],
                json.dumps(sorted(current["retried"])),
                json.dumps(sorted(current["intros"])),
                current["paused_stage"],
                json.dumps(current["pending_change"]) if current.get("pending_change") else None,
                _now(),
            ),
        )
        self.db.commit()

    def quiet_conversations(self, since: str, until: str) -> list[sqlite3.Row]:
        """The families part-way through a check whose last message was between these times."""
        return self.db.execute(
            """SELECT channel, sender_id, child_id, assessment_id FROM conversation
                WHERE stage IN ('opening', 'asking') AND assessment_id IS NOT NULL
                  AND updated_at BETWEEN ? AND ?""",
            (since, until),
        ).fetchall()

    def clear_conversation(self, channel: str, sender_id: str) -> None:
        self.db.execute("DELETE FROM conversation WHERE channel=? AND sender_id=?", (channel, sender_id))
        self.db.commit()
