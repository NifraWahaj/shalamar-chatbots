"""Wrong sign-in codes, counted per number, so a code cannot be guessed (src/shalamar/signup.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, normalise_phone


class SignIn(Connection):
    # ---- wrong codes, per number --------------------------------------------------------------
    def family_signin(self, phone: str) -> dict:
        r = self.db.execute("SELECT * FROM family_signin WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return dict(r) if r else {"phone": normalise_phone(phone), "failures": 0, "locked_until": None}

    def set_family_signin(self, phone: str, failures: int, locked_until: str | None) -> None:
        self.db.execute(
            """INSERT INTO family_signin (phone, failures, locked_until) VALUES (?,?,?)
               ON CONFLICT(phone) DO UPDATE SET failures=excluded.failures, locked_until=excluded.locked_until""",
            (normalise_phone(phone), failures, locked_until),
        )
        self.db.commit()
