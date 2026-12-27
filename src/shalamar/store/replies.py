"""The replies: each is kept in the same save as the answer it belongs to, so one the service was stopped
before sending is known when it starts again; and for a while after it has gone, so one WhatsApp later
reports as never delivered is known by its words."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from shalamar.store.base import Connection, _now

# WhatsApp keeps trying to deliver a message for up to 30 days before it reports it as failed.
KEPT = timedelta(days=30)


class Replies(Connection):
    def keep_reply(
        self, channel: str, sender_id: str, programme: str, items: str, *, token: str = "", message_id: str = "",
        case_ref: str | None = None,
    ) -> int:  # fmt: skip
        """A reply about to be sent: its `items` (items.to_json), the state on its buttons (`token`), the
        family's message it answers and the case it is about."""
        done = self.db.execute(
            """INSERT INTO reply (channel, sender_id, programme, message_id, case_ref, token, items, at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (channel, sender_id, programme, message_id, case_ref, token, items, _now()),
        )
        self.db.commit()
        return int(done.lastrowid or 0)

    def reply_reached(self, reply_id: int, sent: int) -> None:
        """Its first `sent` items have gone."""
        self.db.execute("UPDATE reply SET sent=? WHERE id=?", (sent, reply_id))
        self.db.commit()

    def reply_done(self, reply_id: int) -> None:
        """All of it has gone, or none of it will: crossed off, with the message it answers."""
        with self.db:
            self.db.execute("DELETE FROM arrived WHERE id=(SELECT message_id FROM reply WHERE id=?)", (reply_id,))
            self.db.execute("UPDATE reply SET done_at=? WHERE id=?", (_now(), reply_id))
            before = (datetime.now(UTC) - KEPT).isoformat(timespec="seconds")
            self.db.execute("DELETE FROM reply WHERE done_at < ?", (before,))

    def reply(self, reply_id: int) -> dict | None:
        """One reply, waiting or gone."""
        r = self.db.execute("SELECT * FROM reply WHERE id=?", (reply_id,)).fetchone()
        return dict(r) if r else None

    def replies_waiting(self, channel: str, sender_id: str) -> list[dict]:
        """This number's replies that were never sent in full, the oldest first."""
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM reply WHERE channel=? AND sender_id=? AND done_at IS NULL ORDER BY id",
                (channel, sender_id),
            )
        ]

    def numbers_waiting(self, channel: str) -> list[str]:
        """The numbers with a reply that was never sent in full."""
        rows = self.db.execute(
            "SELECT DISTINCT sender_id FROM reply WHERE channel=? AND done_at IS NULL ORDER BY id", (channel,)
        )
        return [r["sender_id"] for r in rows]
