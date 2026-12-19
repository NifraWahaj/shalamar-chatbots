"""Who may use the chatbot: enrolment, consent, access (src/shalamar/access.py)."""

from __future__ import annotations

from shalamar.store.base import (
    Connection,
    _now,
    normalise_phone,
)


class Access(Connection):
    def enrol(self, phone: str, mr_number: str, otp_hash: str, otp_expires_at: str, by: str = "") -> None:
        self.db.execute(
            """INSERT INTO enrolment (phone, mr_number, otp_hash, otp_expires_at,
                                      enabled, enrolled_by, created_at, verified_at)
               VALUES (?,?,?,?,1,?,?,NULL)
               ON CONFLICT(phone) DO UPDATE SET
                 mr_number=excluded.mr_number, otp_hash=excluded.otp_hash,
                 otp_expires_at=excluded.otp_expires_at,
                 enabled=1, enrolled_by=excluded.enrolled_by,
                 created_at=excluded.created_at, verified_at=NULL""",
            (normalise_phone(phone), mr_number, otp_hash, otp_expires_at, by, _now()),
        )
        self.db.commit()

    def enrolment(self, phone: str) -> dict | None:
        r = self.db.execute("SELECT * FROM enrolment WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return dict(r) if r else None

    def set_consent(self, phone: str, answer: str) -> None:
        """The family's answer to the pilot consent: 'agreed' or 'declined'."""
        self.db.execute(
            "UPDATE enrolment SET consent=?, consent_at=? WHERE phone=?", (answer, _now(), normalise_phone(phone))
        )
        self.db.commit()

    def grant_access(self, phone: str) -> None:
        """The code was right: access for the whole pilot."""
        self.db.execute(
            """UPDATE enrolment SET verified_at=?,
                                    otp_hash=NULL, otp_expires_at=NULL
               WHERE phone=?""",
            (_now(), normalise_phone(phone)),
        )
        self.db.commit()

    def set_enabled(self, phone: str, enabled: bool) -> bool:
        cur = self.db.execute("UPDATE enrolment SET enabled=? WHERE phone=?", (int(enabled), normalise_phone(phone)))
        self.db.commit()
        return cur.rowcount > 0

    def enrolments(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM enrolment ORDER BY created_at DESC")]

    def update_enrolment_mr(self, phone: str, mr_number: str) -> None:
        self.db.execute("UPDATE enrolment SET mr_number=? WHERE phone=?", (mr_number, normalise_phone(phone)))
        self.db.commit()
