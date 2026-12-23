"""Every programme's sign-in codes, kept by the platform (src/shalamar/codes.py): one per subject
(a child, for paediatrics), only ever as a hash, for the number it was given for."""

from __future__ import annotations

from shalamar.store.base import Connection, _now, normalise_phone


class Codes(Connection):
    def set_code(
        self, programme: str, subject: str, otp_hash: str, otp_expires_at: str, *, phone: str, by: str = ""
    ) -> None:
        """A new code for the subject; an earlier one stops working, and the subject can be used
        again only once the new one is sent (a lost or new phone)."""
        self.db.execute(
            """INSERT INTO access_code (programme, subject, phone, otp_hash, otp_expires_at, verified_at,
                                        issued_by, issued_at)
               VALUES (?,?,?,?,?,NULL,?,?)
               ON CONFLICT(programme, subject) DO UPDATE SET
                 phone=excluded.phone, otp_hash=excluded.otp_hash, otp_expires_at=excluded.otp_expires_at,
                 verified_at=NULL, issued_by=excluded.issued_by, issued_at=excluded.issued_at""",
            (programme, subject, normalise_phone(phone) if phone else "", otp_hash, otp_expires_at, by, _now()),
        )
        self.db.commit()

    def code(self, programme: str, subject: str) -> dict | None:
        r = self.db.execute(
            "SELECT * FROM access_code WHERE programme=? AND subject=?", (programme, subject)
        ).fetchone()
        return dict(r) if r else None

    def codes_waiting(self, phone: str) -> list[dict]:
        """The codes given for this number and not yet used (expired ones included: the caller
        checks the time)."""
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM access_code WHERE phone=? AND otp_hash IS NOT NULL AND verified_at IS NULL",
                (normalise_phone(phone),),
            )
        ]

    def unused_codes(self, programmes: set[str]) -> set[tuple[str, str]]:
        """Each number with a code of one of these programmes given and not used, in time still or
        not: (the number, the programme)."""
        marks = ",".join("?" * len(programmes))
        rows = self.db.execute(
            f"SELECT DISTINCT phone, programme FROM access_code WHERE verified_at IS NULL AND phone!='' AND programme IN ({marks})",
            sorted(programmes),
        )
        return {(r[0], r[1]) for r in rows}

    def accept_code(self, programme: str, subject: str) -> None:
        """The code was right: the subject can be used for the whole pilot."""
        at = _now()
        self.db.execute(
            "UPDATE access_code SET verified_at=?, otp_hash=NULL, otp_expires_at=NULL WHERE programme=? AND subject=?",
            (at, programme, subject),
        )
        # Kept apart, as a new code clears verified_at: that this number has had the programme open.
        self.db.execute(
            """INSERT OR IGNORE INTO code_once_accepted (phone, programme, at)
               SELECT phone, programme, ? FROM access_code WHERE programme=? AND subject=? AND phone != ''""",
            (at, programme, subject),
        )
        self.db.commit()

    def programme_unlocked(self, phone: str, programme: str) -> bool:
        """Whether one of this programme's codes has been accepted on this number."""
        r = self.db.execute(
            "SELECT 1 FROM access_code WHERE phone=? AND programme=? AND verified_at IS NOT NULL LIMIT 1",
            (normalise_phone(phone), programme),
        ).fetchone()
        return r is not None

    def code_once_accepted(self, phone: str, programme: str) -> bool:
        """Whether a code of this programme has ever been accepted on this number, even if every one
        has since been replaced by a new code that is still waiting."""
        r = self.db.execute(
            "SELECT 1 FROM code_once_accepted WHERE phone=? AND programme=?", (normalise_phone(phone), programme)
        ).fetchone()
        return r is not None

    def code_accepted(self, programme: str, subject: str) -> bool:
        row = self.code(programme, subject)
        return row is not None and bool(row.get("verified_at"))
