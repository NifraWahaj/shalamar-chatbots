"""One number, several chatbots: the programmes a number is registered for, and which chatbot its
messages are going to (src/shalamar/router.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _now, normalise_phone


class Routing(Connection):
    def programmes(self, phone: str) -> set[str]:
        """The programmes this number may use; empty for a number that is not registered."""
        r = self.db.execute("SELECT programmes FROM enrolment WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return {p for p in (r[0] or "").split(",") if p} if r else set()

    def set_programmes(self, phone: str, programmes: set[str]) -> None:
        """The programmes a registered number may use from now on. One taken away: its codes not yet
        used stop working at once, and it no longer counts as once open (no emergency reply while a
        code waits: router._urgent_while_code_waits); a code already used stays on record, so giving
        the programme back opens it again."""
        phone = normalise_phone(phone)
        taken = self.programmes(phone) - set(programmes)
        self.db.execute("UPDATE enrolment SET programmes=? WHERE phone=?", (",".join(sorted(programmes)), phone))
        for p in taken:
            self.db.execute(
                """UPDATE access_code SET otp_hash=NULL, otp_expires_at=NULL
                    WHERE phone=? AND programme=? AND verified_at IS NULL""",
                (phone, p),
            )
            self.db.execute("DELETE FROM code_once_accepted WHERE phone=? AND programme=?", (phone, p))
        for p in programmes:  # given back: open again by the code used before
            self.db.execute(
                """INSERT OR IGNORE INTO code_once_accepted (phone, programme, at)
                   SELECT phone, programme, MIN(verified_at) FROM access_code
                    WHERE phone=? AND programme=? AND verified_at IS NOT NULL GROUP BY phone, programme""",
                (phone, p),
            )
        self.db.commit()

    def route(self, phone: str) -> dict | None:
        r = self.db.execute("SELECT * FROM route WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return dict(r) if r else None

    def save_route(
        self, phone: str, *, bot: str | None, menu_open: bool, finished: bool, at: str | None = None
    ) -> None:
        self.db.execute(
            """INSERT INTO route (phone, bot, menu_open, finished, last_at) VALUES (?,?,?,?,?)
               ON CONFLICT(phone) DO UPDATE SET bot=excluded.bot, menu_open=excluded.menu_open,
                 finished=excluded.finished, last_at=excluded.last_at""",
            (normalise_phone(phone), bot, int(menu_open), int(finished), at or _now()),
        )
        self.db.commit()
