"""Hospital announcements and who each reached (src/shalamar/announcements.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _now


class Announcements(Connection):
    def add_announcement(self, kind: str, text: str, audience: str, audience_label: str, by: str) -> int:
        cur = self.db.execute(
            """INSERT INTO announcement (kind, text, audience, audience_label, sent_by, sent_at)
               VALUES (?,?,?,?,?,?)""",
            (kind, text, audience, audience_label, by, _now()),
        )
        self.db.commit()
        return int(cur.lastrowid or 0)

    def add_announcement_delivery(self, announcement_id: int, phone: str, channel: str, status: str) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO announcement_delivery (announcement_id, phone, channel, status)
               VALUES (?,?,?,?)""",
            (announcement_id, phone, channel, status),
        )
        self.db.commit()

    def announcements(self, limit: int = 100) -> list[dict]:
        """The latest notices, newest first, each with how many families it reached and did not."""
        rows = self.db.execute(
            """SELECT a.*,
                      SUM(CASE WHEN d.status = 'sent' THEN 1 ELSE 0 END) AS sent,
                      SUM(CASE WHEN d.status != 'sent' THEN 1 ELSE 0 END) AS not_sent
               FROM announcement a LEFT JOIN announcement_delivery d ON d.announcement_id = a.id
               GROUP BY a.id ORDER BY a.id DESC LIMIT ?""",
            (limit,),
        )
        return [dict(r) for r in rows]

    def announcement_phones(self, announcement_id: int) -> list[str]:
        return [
            r[0]
            for r in self.db.execute(
                "SELECT phone FROM announcement_delivery WHERE announcement_id=?", (announcement_id,)
            )
        ]

    def last_channel(self, phone: str) -> tuple[str, str] | None:
        """The channel this number last wrote on, and when."""
        r = self.db.execute(
            """SELECT channel, at FROM message WHERE sender_id=? AND direction='in'
               ORDER BY at DESC LIMIT 1""",
            (phone,),
        ).fetchone()
        return (r[0], r[1]) if r else None
