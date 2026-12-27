"""How each family is spoken to: the language they chose, and whether they want the questions
read aloud (the language question and the read-aloud question, bots/paediatrics/src/shalamar_paediatrics/conversation/flow.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _now, normalise_phone


class Language(Connection):
    def family_language(self, phone: str) -> str | None:
        r = self.db.execute("SELECT language FROM family_language WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return r[0] if r else None

    def set_family_language(self, phone: str, language: str) -> None:
        self.db.execute(
            """INSERT INTO family_language (phone, language, chosen_at) VALUES (?,?,?)
               ON CONFLICT(phone) DO UPDATE SET language=excluded.language, chosen_at=excluded.chosen_at""",
            (normalise_phone(phone), language, _now()),
        )
        self.db.commit()

    def family_read_aloud(self, phone: str) -> bool | None:
        """True if this family asked for voice notes, False if they said no, None if not asked."""
        r = self.db.execute(
            "SELECT read_aloud FROM family_language WHERE phone=?", (normalise_phone(phone),)
        ).fetchone()
        return None if not r or r[0] is None else bool(r[0])

    def set_family_read_aloud(self, phone: str, wanted: bool) -> None:
        """Kept on the language row, which the family always has by the time this is asked; the
        INSERT is only for a number that somehow reaches this without choosing a language."""
        self.db.execute(
            """INSERT INTO family_language (phone, language, chosen_at, read_aloud) VALUES (?,?,?,?)
               ON CONFLICT(phone) DO UPDATE SET read_aloud=excluded.read_aloud""",
            (normalise_phone(phone), "en", _now(), int(wanted)),
        )
        self.db.commit()
