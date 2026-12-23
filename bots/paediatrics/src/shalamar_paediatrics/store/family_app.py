"""The families' web app: sign-in sessions and notification subscriptions
(src/shalamar/family_app.py, src/shalamar/push.py)."""

from __future__ import annotations

from shalamar.store.base import _now, normalise_phone
from shalamar_paediatrics.store.base import Part


class FamilyApp(Part):
    # ---- sessions: the token itself is never stored, only its hash ----------------------------
    def add_family_session(self, token_hash: str, phone: str, expires_at: str) -> None:
        self.db.execute(
            "INSERT INTO family_session (token_hash, phone, created_at, expires_at) VALUES (?,?,?,?)",
            (token_hash, normalise_phone(phone), _now(), expires_at),
        )
        self.db.commit()

    def family_session(self, token_hash: str) -> dict | None:
        r = self.db.execute("SELECT * FROM family_session WHERE token_hash=?", (token_hash,)).fetchone()
        return dict(r) if r else None

    def touch_family_session(self, token_hash: str, expires_at: str) -> None:
        self.db.execute("UPDATE family_session SET expires_at=? WHERE token_hash=?", (expires_at, token_hash))
        self.db.commit()

    def end_family_session(self, token_hash: str) -> None:
        self.db.execute("DELETE FROM family_session WHERE token_hash=?", (token_hash,))
        self.db.commit()

    def end_family_sessions(self, phone: str) -> None:
        """Every session of one number: its access switched off, or the family removed."""
        self.db.execute("DELETE FROM family_session WHERE phone=?", (normalise_phone(phone),))
        self.db.commit()

    # ---- where to send notifications ----------------------------------------------------------
    def add_push_subscription(self, phone: str, endpoint: str, p256dh: str, auth: str) -> None:
        """One browser's subscription. The same browser subscribing again (or for another
        number, after signing in as someone else) replaces its earlier one."""
        self.db.execute(
            """INSERT INTO push_subscription (endpoint, phone, p256dh, auth, created_at) VALUES (?,?,?,?,?)
               ON CONFLICT(endpoint) DO UPDATE SET phone=excluded.phone, p256dh=excluded.p256dh,
                 auth=excluded.auth, created_at=excluded.created_at""",
            (endpoint, normalise_phone(phone), p256dh, auth, _now()),
        )
        self.db.commit()

    def push_subscriptions(self, phone: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM push_subscription WHERE phone=? ORDER BY created_at", (normalise_phone(phone),)
            )
        ]

    def remove_push_subscription(self, endpoint: str, phone: str | None = None) -> bool:
        """Remove a subscription: the browser said it no longer wants notifications, or the push
        service said it is gone. With `phone`, only if it belongs to that number."""
        if phone is None:
            cur = self.db.execute("DELETE FROM push_subscription WHERE endpoint=?", (endpoint,))
        else:
            cur = self.db.execute(
                "DELETE FROM push_subscription WHERE endpoint=? AND phone=?", (endpoint, normalise_phone(phone))
            )
        self.db.commit()
        return cur.rowcount > 0
