"""Where each family's conversation is, every message, what waits to be sent, and the chatbot stopped or paused."""

from __future__ import annotations

import json
import sqlite3

from shalamar import urdu
from shalamar.store.base import (
    Connection,
    _now,
    _written,
)


class Conversations(Connection):
    def get_conversation(self, channel: str, sender_id: str) -> dict | None:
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
            "opening_text": r["opening_text"],
            "pending_age": r["pending_age"],
            "speaker": r["speaker"],
            "paused_stage": r["paused_stage"],
            "pending_change": json.loads(r["pending_change"]) if r["pending_change"] else None,
            "updated_at": r["updated_at"],
        }

    def save_conversation(self, channel: str, sender_id: str, **fields) -> None:
        current = self.get_conversation(channel, sender_id) or {
            "child_id": None,
            "assessment_id": None,
            "stage": "identify",
            "pending": None,
            "retried": set(),
            "intros": set(),
            "opening_text": "",
            "pending_age": None,
            "speaker": None,
            "paused_stage": None,
            "pending_change": None,
        }
        current.update(fields)
        self.db.execute(
            """INSERT INTO conversation
                 (channel, sender_id, child_id, assessment_id, stage, pending, retried, intros, opening_text, pending_age, speaker, paused_stage, pending_change, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(channel, sender_id) DO UPDATE SET
                 child_id=excluded.child_id, assessment_id=excluded.assessment_id,
                 stage=excluded.stage, pending=excluded.pending,
                 retried=excluded.retried, intros=excluded.intros,
                 opening_text=excluded.opening_text, pending_age=excluded.pending_age,
                 speaker=excluded.speaker, paused_stage=excluded.paused_stage,
                 pending_change=excluded.pending_change, updated_at=excluded.updated_at""",
            (
                channel,
                sender_id,
                current["child_id"],
                current["assessment_id"],
                current["stage"],
                current["pending"],
                json.dumps(sorted(current["retried"])),
                json.dumps(sorted(current["intros"])),
                current["opening_text"],
                current["pending_age"],
                current["speaker"],
                current["paused_stage"],
                json.dumps(current["pending_change"]) if current.get("pending_change") else None,
                _now(),
            ),
        )
        self.db.commit()

    def log_message(
        self,
        channel: str,
        sender_id: str,
        direction: str,
        *,
        kind: str = "",
        text: str = "",
        data: dict | None = None,
        assessment_id: str | None = None,
    ) -> None:
        self.db.execute(
            """INSERT INTO message (channel, sender_id, assessment_id, direction, kind, text, data, at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                channel,
                sender_id,
                assessment_id,
                direction,
                kind,
                text or "",
                json.dumps(data or {}, default=str),
                _now(),
            ),
        )
        self.db.commit()

    def attach_messages(self, channel: str, sender_id: str, assessment_id: str) -> None:
        """Messages exchanged before an assessment existed (what is wrong,
        the name, the age) belong to it once it starts."""
        self.db.execute(
            """UPDATE message SET assessment_id=? WHERE channel=? AND sender_id=?
                 AND assessment_id IS NULL""",
            (assessment_id, channel, sender_id),
        )
        self.db.commit()

    def hold(self, household_id: str, *, by: str = "", note: str = "") -> None:
        self.db.execute(
            """INSERT INTO hold (household_id, at, by, note, after_id) VALUES (?,?,?,?,?)
               ON CONFLICT(household_id) DO UPDATE SET at=excluded.at, by=excluded.by,
                 note=excluded.note, after_id=excluded.after_id""",
            (household_id, _now(), by, note, self._last_message_id()),
        )
        self.db.commit()

    def mark_seen(self, household_id: str) -> None:
        """Staff have acted (sent a message): count new messages from here.
        By message order, not time - times are to the second, so a message
        in the same second as the stop was being counted as after it."""
        self.db.execute("UPDATE hold SET after_id=? WHERE household_id=?", (self._last_message_id(), household_id))
        self.db.commit()

    def _last_message_id(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(id), 0) FROM message").fetchone()[0]

    def release(self, household_id: str) -> None:
        self.db.execute("DELETE FROM hold WHERE household_id=?", (household_id,))
        self.db.commit()

    def held(self, household_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM hold WHERE household_id=?", (household_id,)).fetchone()
        return dict(r) if r else None

    def paused_all(self) -> dict | None:
        r = self.db.execute("SELECT * FROM pause_all WHERE id = 1").fetchone()
        return dict(r) if r else None

    def pause_all(self, *, by: str, reason: str, note: str = "") -> dict:
        self.db.execute(
            "INSERT OR IGNORE INTO pause_all (id, at, by, reason, note) VALUES (1,?,?,?,?)", (_now(), by, reason, note)
        )
        self.db.commit()
        return _written(self.paused_all())

    def resume_all(self) -> dict | None:
        """Ends the pause; returns it (None if it was not paused)."""
        was = self.paused_all()
        self.db.execute("DELETE FROM pause_all WHERE id = 1")
        self.db.commit()
        return was

    def record_notice(self, kind: str, since: str, channel: str, sender_id: str) -> bool:
        """True the first time this number is told (for this stop or pause), False after."""
        cur = self.db.execute(
            """INSERT OR IGNORE INTO unavailable_notice (kind, since, channel, sender_id, at)
               VALUES (?,?,?,?,?)""",
            (kind, since, channel, sender_id, _now()),
        )
        self.db.commit()
        return cur.rowcount > 0

    def notices(self, kind: str, since: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM unavailable_notice WHERE kind=? AND since=? ORDER BY at", (kind, since)
            )
        ]

    def clear_notices(self, kind: str, since: str, channel: str, sender_ids: list[str]) -> None:
        """Once told it is available again, a later stop (even in the same second) tells them anew."""
        self.db.executemany(
            "DELETE FROM unavailable_notice WHERE kind=? AND since=? AND channel=? AND sender_id=?",
            [(kind, since, channel, s) for s in sender_ids],
        )
        self.db.commit()

    def last_inbound(self, channel: str, sender_id: str) -> str | None:
        r = self.db.execute(
            """SELECT MAX(at) FROM message WHERE channel=? AND sender_id=?
                               AND direction='in'""",
            (channel, sender_id),
        ).fetchone()
        return r[0] if r else None

    def queue_out(self, channel: str, sender_id: str, text: str) -> None:
        text = urdu.say(text, urdu.language_of(self, sender_id))  # for a family who chose Urdu
        self.db.execute(
            "INSERT INTO outbox (channel, sender_id, text, created_at) VALUES (?,?,?,?)",
            (channel, sender_id, text, _now()),
        )
        self.db.commit()

    def take_outbox(self, channel: str, sender_id: str | None = None) -> list[dict]:
        """Unsent staff messages for a channel (and sender), marked sent as
        they are handed over, so each goes out once."""
        q = "SELECT * FROM outbox WHERE channel=? AND sent_at IS NULL"
        args = [channel]
        if sender_id is not None:
            q += " AND sender_id=?"
            args.append(sender_id)
        rows = [dict(r) for r in self.db.execute(q + " ORDER BY id", args).fetchall()]
        for r in rows:
            self.db.execute("UPDATE outbox SET sent_at=? WHERE id=?", (_now(), r["id"]))
        self.db.commit()
        return rows

    def discard_unattached(self, channel: str, sender_id: str) -> None:
        """Close off messages from a start that never reached a child, so the
        next assessment does not inherit them. Kept, but under no assessment."""
        self.db.execute(
            """UPDATE message SET assessment_id='' WHERE channel=? AND sender_id=?
                 AND assessment_id IS NULL""",
            (channel, sender_id),
        )
        self.db.commit()

    def messages(self, assessment_id: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM message WHERE assessment_id=? ORDER BY id", (assessment_id,)).fetchall()
        return [
            {
                "direction": r["direction"],
                "kind": r["kind"],
                "text": r["text"],
                "data": json.loads(r["data"] or "{}"),
                "at": r["at"],
            }
            for r in rows
        ]

    def clear_conversation(self, channel: str, sender_id: str) -> None:
        self.db.execute("DELETE FROM conversation WHERE channel=? AND sender_id=?", (channel, sender_id))
        self.db.commit()

    def seen_message(self, message_id: str) -> bool:
        """True if this message has already been handled.

        Meta retries any webhook it believes failed, so the same message can
        arrive several times. Replaying one would re-answer a question the
        parent answered once, and could advance the assessment on a single
        reply. Recording the id is what makes delivery idempotent.
        """
        try:
            self.db.execute("INSERT INTO seen_message (id, at) VALUES (?,?)", (message_id, _now()))
            self.db.commit()
            return False
        except sqlite3.IntegrityError:
            return True

    def set_doctor(self, channel: str, sender_id: str, by: str, until: str) -> None:
        self.db.execute(
            """INSERT INTO doctor_chat (channel, sender_id, by, until) VALUES (?,?,?,?)
               ON CONFLICT(channel, sender_id) DO UPDATE SET by=excluded.by, until=excluded.until""",
            (channel, sender_id, by, until),
        )
        self.db.commit()

    def doctor_active(self, channel: str, sender_id: str) -> dict | None:
        r = self.db.execute(
            "SELECT * FROM doctor_chat WHERE channel=? AND sender_id=? AND until>?", (channel, sender_id, _now())
        ).fetchone()
        return dict(r) if r else None

    def doctor_chat(self, channel: str, sender_id: str) -> dict | None:
        """The doctor's chat with this family, open or finished but not yet followed up."""
        r = self.db.execute(
            "SELECT * FROM doctor_chat WHERE channel=? AND sender_id=?", (channel, sender_id)
        ).fetchone()
        return dict(r) if r else None

    def finish_doctor(self, channel: str, sender_id: str) -> None:
        """Closed now, but kept until the chatbot has asked its question again."""
        self.db.execute("UPDATE doctor_chat SET until=? WHERE channel=? AND sender_id=?", (_now(), channel, sender_id))
        self.db.commit()

    def last_question(self, channel: str, sender_id: str) -> dict | None:
        """The last question or choice the chatbot showed this family, to ask it again."""
        r = self.db.execute(
            """SELECT kind, text, data FROM message WHERE channel=? AND sender_id=? AND direction='out'
                AND kind IN ('question', 'choice') ORDER BY id DESC LIMIT 1""",
            (channel, sender_id),
        ).fetchone()
        return {"kind": r["kind"], "text": r["text"], "data": json.loads(r["data"] or "{}")} if r else None

    def last_out_kind(self, channel: str, sender_id: str) -> str | None:
        """The kind of the last message this family was sent ("doctor", "question"...)."""
        r = self.db.execute(
            """SELECT kind FROM message WHERE channel=? AND sender_id=? AND direction='out'
                ORDER BY id DESC LIMIT 1""",
            (channel, sender_id),
        ).fetchone()
        return r["kind"] if r else None

    def end_doctor(self, channel: str, sender_id: str) -> None:
        self.db.execute("DELETE FROM doctor_chat WHERE channel=? AND sender_id=?", (channel, sender_id))
        self.db.commit()
