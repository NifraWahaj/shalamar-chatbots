"""Who may use the chatbot: enrolment, each programme's consent, access (src/shalamar/access.py)."""

from __future__ import annotations

from shalamar.store.base import (
    Connection,
    _now,
    normalise_phone,
)


class Access(Connection):
    def enrol(
        self, phone: str, mr_number: str, otp_hash: str, otp_expires_at: str, by: str = "", *, programmes: set[str]
    ) -> None:
        """Registered at the desk for these programmes (a number registered again keeps the ones it
        had, and gets these too): waiting for its code."""
        phone = normalise_phone(phone)
        had = self.db.execute("SELECT programmes FROM enrolment WHERE phone=?", (phone,)).fetchone()
        allowed = {p for p in (had[0] if had else "").split(",") if p} | set(programmes)
        self.db.execute(
            """INSERT INTO enrolment (phone, mr_number, otp_hash, otp_expires_at,
                                      enabled, enrolled_by, created_at, verified_at, programmes)
               VALUES (?,?,?,?,1,?,?,NULL,?)
               ON CONFLICT(phone) DO UPDATE SET
                 mr_number=excluded.mr_number, otp_hash=excluded.otp_hash,
                 otp_expires_at=excluded.otp_expires_at,
                 enabled=1, enrolled_by=excluded.enrolled_by,
                 created_at=excluded.created_at, verified_at=NULL,
                 programmes=excluded.programmes""",
            (phone, mr_number, otp_hash, otp_expires_at, by, _now(), ",".join(sorted(allowed))),
        )
        self.db.commit()

    def enrolment(self, phone: str) -> dict | None:
        r = self.db.execute("SELECT * FROM enrolment WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return dict(r) if r else None

    def set_consent(self, phone: str, programme: str, answer: str) -> None:
        """A number's answer to one programme's consent: 'agreed', 'declined' or 'withdrawn'. Any
        answer but 'agreed' clears its study answer, so a family that agrees again is asked that again."""
        self.db.execute(
            """INSERT INTO consent (phone, programme, answer, at) VALUES (?,?,?,?)
               ON CONFLICT(phone, programme) DO UPDATE SET answer=excluded.answer, at=excluded.at,
                 study=CASE WHEN excluded.answer='agreed' THEN study END,
                 study_at=CASE WHEN excluded.answer='agreed' THEN study_at END""",
            (normalise_phone(phone), programme, answer, _now()),
        )
        self.db.commit()

    def set_study(self, phone: str, programme: str, yes: bool) -> None:
        """A number's answer to one programme's study question, after it agreed to the programme."""
        self.db.execute(
            "UPDATE consent SET study=?, study_at=? WHERE phone=? AND programme=?",
            (int(yes), _now(), normalise_phone(phone), programme),
        )
        self.db.commit()

    def study(self, phone: str, programme: str) -> bool | None:
        """Whether the number said yes to the programme's study; None if it has not been asked."""
        r = self.db.execute(
            "SELECT study FROM consent WHERE phone=? AND programme=?", (normalise_phone(phone), programme)
        ).fetchone()
        return None if not r or r[0] is None else bool(r[0])

    def withdrawn_at(self, phone: str, programme: str) -> str | None:
        """When staff withdrew this number from a programme's study, or None."""
        r = self.db.execute(
            "SELECT at FROM consent WHERE phone=? AND programme=? AND answer='withdrawn'",
            (normalise_phone(phone), programme),
        ).fetchone()
        return r[0] if r else None

    def consent(self, phone: str, programme: str) -> str | None:
        """'agreed', 'declined', 'withdrawn' (by staff, at the family's request), or None if the
        number has not been asked."""
        r = self.db.execute(
            "SELECT answer FROM consent WHERE phone=? AND programme=?", (normalise_phone(phone), programme)
        ).fetchone()
        return r[0] if r else None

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

    # ---- what the platform asked last while signing a number up (src/shalamar/signup.py) --------

    def signup_asking(self, phone: str) -> str | None:
        r = self.db.execute("SELECT asking FROM signup WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return r[0] if r else None

    def set_signup_asking(self, phone: str, asking: str | None) -> None:
        """What is being asked; asked again, it keeps whether the number was told (signup_told)."""
        if asking is None:
            self.db.execute("DELETE FROM signup WHERE phone=?", (normalise_phone(phone),))
        else:
            self.db.execute(
                """INSERT INTO signup (phone, asking, told, at) VALUES (?,?,0,?)
                   ON CONFLICT(phone) DO UPDATE SET
                     told = CASE WHEN signup.asking = excluded.asking THEN signup.told ELSE 0 END,
                     asking=excluded.asking, at=excluded.at""",
                (normalise_phone(phone), asking, _now()),
            )
        self.db.commit()

    def signup_told(self, phone: str) -> bool:
        r = self.db.execute("SELECT told FROM signup WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return bool(r and r[0])

    def set_signup_told(self, phone: str) -> None:
        self.db.execute("UPDATE signup SET told=1 WHERE phone=?", (normalise_phone(phone),))
        self.db.commit()
