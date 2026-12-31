"""Every message with a family, what waits to be sent, the chatbot stopped for a family or paused for
everyone, and a doctor talking with a family."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from shalamar import translation
from shalamar.store.base import (
    Connection,
    _now,
    _written,
    normalise_phone,
)

# A family last answered longer ago than this has left its check: before an update it is not waited for.
IN_A_CHECK = 6 * 60

# A chatbot's case by its own id for it: two chatbots may use the same id. Messages kept before
# they named their chatbot ("") count for any; no programme given, every chatbot's.
_OF_CASE = "case_ref=:ref AND (:programme IS NULL OR programme IN (:programme, ''))"


class Messages(Connection):
    def log_message(
        self,
        channel: str,
        sender_id: str,
        direction: str,
        *,
        kind: str = "",
        text: str = "",
        data: dict | None = None,
        case_ref: str | None = None,
        programme: str = "",
    ) -> None:
        """`programme`: the chatbot it was for, or "" for the platform's own."""
        self.db.execute(
            """INSERT INTO message (channel, sender_id, case_ref, direction, kind, text, data, at, programme)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                channel,
                sender_id,
                case_ref,
                direction,
                kind,
                text or "",
                json.dumps(data or {}, default=str),
                _now(),
                programme,
            ),
        )
        self.db.commit()

    def log_not_sent(
        self, channel: str, sender_id: str, text: str, why: str, *, case_ref: str | None = None, programme: str = ""
    ) -> None:
        """Words that never reached the family, for the case page. In no direction of its own ("none"), so
        nothing that reads what the family was sent, or wrote, takes it for either."""
        self.log_message(channel, sender_id, "none", kind="not_sent", text=text, data={"why": why},
                         case_ref=case_ref, programme=programme)  # fmt: skip

    def attach_messages(self, channel: str, sender_id: str, case_ref: str, programme: str) -> None:
        """Messages exchanged before an assessment existed (what is wrong,
        the name, the age) belong to it once it starts: this chatbot's and
        the platform's own (its menu), which become this chatbot's; never
        another chatbot's."""
        self.db.execute(
            """UPDATE message SET case_ref=?, programme=? WHERE channel=? AND sender_id=?
                 AND case_ref IS NULL AND programme IN (?, '')""",
            (case_ref, programme, channel, sender_id, programme),
        )
        self.db.commit()

    def hold(self, household_id: str, programme: str, *, by: str = "", note: str = "") -> None:
        """Staff have stopped this programme's chatbot for the family."""
        self.db.execute(
            """INSERT INTO hold (household_id, programme, at, by, note, after_id) VALUES (?,?,?,?,?,?)
               ON CONFLICT(household_id, programme) DO UPDATE SET at=excluded.at, by=excluded.by,
                 note=excluded.note, after_id=excluded.after_id""",
            (household_id, programme, _now(), by, note, self._last_message_id()),
        )
        self.db.commit()

    def mark_seen(self, household_id: str, programme: str) -> None:
        """Staff have acted (sent a message): count new messages from here.
        By message order, not time - times are to the second, so a message
        in the same second as the stop was being counted as after it."""
        self.db.execute(
            "UPDATE hold SET after_id=? WHERE household_id=? AND programme=?",
            (self._last_message_id(), household_id, programme),
        )
        self.db.commit()

    def _last_message_id(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(id), 0) FROM message").fetchone()[0]

    def release(self, household_id: str, programme: str) -> None:
        self.db.execute("DELETE FROM hold WHERE household_id=? AND programme=?", (household_id, programme))
        self.db.commit()

    def first_contact(
        self, case_ref: str, programme: str | None = None, *, from_family: bool = False
    ) -> tuple[str, str] | None:
        """The channel and number a case's first message was on (`from_family`: the first the
        family wrote)."""
        r = self.db.execute(
            f"""SELECT channel, sender_id FROM message WHERE {_OF_CASE}
                AND (:family = 0 OR direction='in') ORDER BY id LIMIT 1""",
            {"ref": case_ref, "programme": programme, "family": int(from_family)},
        ).fetchone()
        return (r["channel"], r["sender_id"]) if r else None

    def last_contact(self, case_ref: str) -> tuple[str, str] | None:
        """The channel and number a case's latest message was on: where to reach the family now."""
        r = self.db.execute(
            "SELECT channel, sender_id FROM message WHERE case_ref=? ORDER BY id DESC LIMIT 1", (case_ref,)
        ).fetchone()
        return (r["channel"], r["sender_id"]) if r else None

    def last_sent(self, channel: str, sender_id: str) -> dict | None:
        """What this family was last sent: its kind, words and data."""
        r = self.db.execute(
            """SELECT kind, text, data FROM message WHERE channel=? AND sender_id=? AND direction='out'
                ORDER BY id DESC LIMIT 1""",
            (channel, sender_id),
        ).fetchone()
        return {"kind": r["kind"], "text": r["text"], "data": json.loads(r["data"] or "{}")} if r else None

    def case_now(self, channel: str, sender_id: str, programme: str) -> str | None:
        """The case this number's latest message with this programme's chatbot was about."""
        r = self.db.execute(
            "SELECT case_ref FROM message WHERE channel=? AND sender_id=? AND programme=? ORDER BY id DESC LIMIT 1",
            (channel, sender_id, programme),
        ).fetchone()
        return (r["case_ref"] or None) if r else None

    def last_message_at(self, case_ref: str, programme: str | None = None) -> str | None:
        """When a case's latest message was."""
        return self.db.execute(
            f"SELECT MAX(at) FROM message WHERE {_OF_CASE} AND direction != 'none'",
            {"ref": case_ref, "programme": programme},
        ).fetchone()[0]

    def written_since_hold(self, household_id: str, case_ref: str, programme: str) -> int:
        """How many messages the family wrote on this case since staff stopped its chatbot for them."""
        return self.db.execute(
            f"""SELECT COUNT(*) FROM message WHERE {_OF_CASE} AND direction='in' AND id >
                  (SELECT after_id FROM hold h WHERE h.household_id=:home AND h.programme=:programme)""",
            {"home": household_id, "ref": case_ref, "programme": programme},
        ).fetchone()[0]

    def held(self, household_id: str, programme: str = "") -> dict | None:
        """The stop of this programme's chatbot for a family; without a programme, of any of theirs."""
        r = self.db.execute(
            "SELECT * FROM hold WHERE household_id=? AND ? IN ('', programme) ORDER BY at LIMIT 1",
            (household_id, programme),
        ).fetchone()
        return dict(r) if r else None

    def paused(self, programme: str = "") -> dict | None:
        """The pause that holds this programme's chatbot for every family: of every chatbot
        (`programme` "") if there is one, else its own; one that lets families finish only when no
        other holds it. Without a programme, only the first."""
        r = self.db.execute(
            "SELECT * FROM pause WHERE programme IN ('', ?) ORDER BY finishing, programme LIMIT 1", (programme,)
        ).fetchone()
        return dict(r) if r else None

    def paused_for(self, programme: str, phone: str) -> dict | None:
        """The pause that holds this programme's chatbot for this number: none when the pause lets
        families finish (`finishing`) and this one is in the middle of a check with it."""
        pause = self.paused(programme)
        if pause and pause["finishing"] and normalise_phone(phone) in self.in_a_check(IN_A_CHECK, programme):
            return None
        return pause

    def in_a_check(self, minutes: int, programme: str = "") -> set[str]:
        """The numbers in the middle of a check, with this programme's chatbot or any (""), that were
        last answered within this many minutes."""
        since = datetime.now(UTC) - timedelta(minutes=minutes)
        rows = self.db.execute(
            """SELECT phone, last_at FROM route
                WHERE finished=0 AND bot IS NOT NULL AND ? IN ('', bot) AND last_at IS NOT NULL""",
            (programme,),
        )
        return {r["phone"] for r in rows if datetime.fromisoformat(r["last_at"]) >= since}

    def pause(self, programme: str = "", *, by: str, reason: str, note: str = "", finishing: bool = False) -> dict:
        """Pause one programme's chatbot for every family, or every chatbot (""). `finishing`: families
        in the middle of a check may finish it."""
        self.db.execute(
            "INSERT OR IGNORE INTO pause (programme, at, by, reason, note, finishing) VALUES (?,?,?,?,?,?)",
            (programme, _now(), by, reason, note, int(finishing)),
        )
        self.db.commit()
        return _written(self.paused(programme))

    def end_pause(self, programme: str = "") -> dict | None:
        """Ends that pause; returns it (None if there was none)."""
        r = self.db.execute("SELECT * FROM pause WHERE programme=?", (programme,)).fetchone()
        self.db.execute("DELETE FROM pause WHERE programme=?", (programme,))
        self.db.commit()
        return dict(r) if r else None

    def record_notice(self, kind: str, since: str, channel: str, sender_id: str, programme: str) -> bool:
        """True the first time this number is told (for this stop or pause, by this programme's
        chatbot), False after."""
        cur = self.db.execute(
            """INSERT OR IGNORE INTO unavailable_notice (kind, since, channel, sender_id, programme, at)
               VALUES (?,?,?,?,?,?)""",
            (kind, since, channel, sender_id, programme, _now()),
        )
        self.db.commit()
        return cur.rowcount > 0

    def notices(self, kind: str, since: str, programme: str = "") -> list[dict]:
        """Who was told, by this programme's chatbot, or by any ("")."""
        return [
            dict(r)
            for r in self.db.execute(
                """SELECT * FROM unavailable_notice WHERE kind=? AND since=? AND ? IN ('', programme)
                    ORDER BY at""",
                (kind, since, programme),
            )
        ]

    def clear_notice(self, notice: dict) -> None:
        """Once told it is available again, a later stop (even in the same second) tells them anew."""
        self.db.execute(
            """DELETE FROM unavailable_notice WHERE kind=:kind AND since=:since AND channel=:channel
                AND sender_id=:sender_id AND programme=:programme""",
            notice,
        )
        self.db.commit()

    def last_inbound(self, channel: str, sender_id: str) -> str | None:
        r = self.db.execute(
            """SELECT MAX(at) FROM message WHERE channel=? AND sender_id=?
                               AND direction='in'""",
            (channel, sender_id),
        ).fetchone()
        return r[0] if r else None

    def queue_out(self, channel: str, sender_id: str, text: str) -> int:
        """Left for the WhatsApp service to send; its place in the outbox."""
        text = translation.say(text, translation.language_of(self, sender_id))  # in the language the family chose
        added = self.db.execute(
            "INSERT INTO outbox (channel, sender_id, text, created_at) VALUES (?,?,?,?)",
            (channel, sender_id, text, _now()),
        )
        self.db.commit()
        return int(added.lastrowid or 0)

    def outbox_withdraw(self, row_id: int) -> bool:
        """Taken back before it was sent; False if it had gone already."""
        gone = self.db.execute("DELETE FROM outbox WHERE id=? AND sent_at IS NULL", (row_id,)).rowcount
        self.db.commit()
        return gone > 0

    def outbox_waiting(self, channel: str, sender_id: str | None = None) -> list[dict]:
        """Unsent staff messages for a channel (and sender), the oldest first."""
        q = "SELECT * FROM outbox WHERE channel=? AND sent_at IS NULL"
        args = [channel]
        if sender_id is not None:
            q += " AND sender_id=?"
            args.append(sender_id)
        return [dict(r) for r in self.db.execute(q + " ORDER BY id", args).fetchall()]

    def outbox_sent(self, row_id: int) -> None:
        """It has gone, or could not: marked after it is tried, so a stop before then does not lose it."""
        self.db.execute("UPDATE outbox SET sent_at=? WHERE id=?", (_now(), row_id))
        self.db.commit()

    def take_outbox(self, channel: str, sender_id: str | None = None) -> list[dict]:
        """The unsent staff messages for a channel (and sender), all marked sent."""
        rows = self.outbox_waiting(channel, sender_id)
        for r in rows:
            self.outbox_sent(r["id"])
        return rows

    def discard_unattached(self, channel: str, sender_id: str) -> None:
        """Close off messages from a start that never reached a child, so the
        next assessment does not inherit them. Kept, but under no assessment."""
        self.db.execute(
            """UPDATE message SET case_ref='' WHERE channel=? AND sender_id=?
                 AND case_ref IS NULL""",
            (channel, sender_id),
        )
        self.db.commit()

    def messages(self, case_ref: str, programme: str | None = None) -> list[dict]:
        rows = self.db.execute(
            f"SELECT * FROM message WHERE {_OF_CASE} ORDER BY id", {"ref": case_ref, "programme": programme}
        ).fetchall()
        return [
            {
                "id": r["id"],
                "direction": r["direction"],
                "kind": r["kind"],
                "text": r["text"],
                "data": json.loads(r["data"] or "{}"),
                "at": r["at"],
            }
            for r in rows
        ]

    def seen_message(self, message_id: str) -> bool:
        """True if this message has already been handled.

        Meta retries any webhook it believes failed, so the same message can
        arrive several times. Replaying one would re-answer a question the
        parent answered once, and could advance the assessment on a single
        reply. Recording the id is what makes delivery idempotent.
        """
        # OR IGNORE, and always committed: a repeat raising inside the write would leave its
        # transaction open, holding the database's write lock from every other family (review H1).
        added = self.db.execute(
            "INSERT OR IGNORE INTO seen_message (id, at) VALUES (?,?)", (message_id, _now())
        ).rowcount
        self.db.commit()
        return added == 0

    def note_arrived(self, messages: list[tuple[str, str] | tuple[str, str, int | None]]) -> None:
        """These messages (id, sender, and when WhatsApp says it was sent, if known) are here and about
        to be handled: written before Meta is told so, since Meta never sends again what it was told
        arrived."""
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO arrived (id, sender_id, at, sent_at) VALUES (?,?,?,?)",
                [(m[0], m[1], _now(), m[2] if len(m) > 2 else None) for m in messages],
            )

    def sent_earlier_waiting(self, sender: str, message_id: str, sent_at: int | None) -> bool:
        """Whether a message this family sent before this one has arrived and is still being handled.
        Sent earlier by WhatsApp's own time (whole seconds); in the same second, the one written down
        first. A message with no time of its own waits for none."""
        if sent_at is None:
            return False
        row = self.db.execute(
            """SELECT 1 FROM arrived WHERE sender_id=? AND id<>? AND sent_at IS NOT NULL
               AND (sent_at<? OR (sent_at=? AND rowid<(SELECT rowid FROM arrived WHERE id=?))) LIMIT 1""",
            (sender, message_id, sent_at, sent_at, message_id),
        ).fetchone()
        return row is not None

    def arrived_done(self, message_ids: list[str]) -> None:
        """Handled, or answered as one that could not be."""
        with self.db:
            self.db.executemany("DELETE FROM arrived WHERE id=?", [(m,) for m in message_ids])

    def cut_off(self) -> dict[str, list[str]]:
        """Messages that arrived and were never finished with, by sender, the oldest first."""
        out: dict[str, list[str]] = {}
        for r in self.db.execute("SELECT id, sender_id FROM arrived ORDER BY sender_id, coalesce(sent_at, 0), rowid"):
            out.setdefault(r["sender_id"], []).append(r["id"])
        return out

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
