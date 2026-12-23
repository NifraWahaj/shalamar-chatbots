"""The people registered for a chatbot that keeps none of its own (`Description.registers`,
src/shalamar/plug.py): each belongs to one programme and one number, with the details its chatbot
declared, as staff entered them. A person's id is their code's subject (src/shalamar/codes.py)."""

from __future__ import annotations

import json

from shalamar.store.base import Connection, _new_id, _now, normalise_phone


class People(Connection):
    def add_person(self, programme: str, phone: str, details: dict[str, str], by: str = "") -> str:
        pid = _new_id()
        self.db.execute(
            "INSERT INTO person (id, programme, phone, details, added_by, added_at) VALUES (?,?,?,?,?,?)",
            (pid, programme, normalise_phone(phone), json.dumps(details), by, _now()),
        )
        self.db.commit()
        return pid

    def edit_person(self, programme: str, person_id: str, details: dict[str, str]) -> None:
        self.db.execute(
            "UPDATE person SET details=? WHERE id=? AND programme=?", (json.dumps(details), person_id, programme)
        )
        self.db.commit()

    def person(self, programme: str, person_id: str) -> dict | None:
        """One of this programme's people; None for another programme's."""
        r = self.db.execute("SELECT * FROM person WHERE id=? AND programme=?", (person_id, programme)).fetchone()
        return _person(r) if r else None

    def people_by_id(self, ids: list[str]) -> list[dict]:
        """Any programme's people with these ids: for the Audit Log, which keeps ids only."""
        out = []
        for i in range(0, len(ids), 500):
            some = ids[i : i + 500]
            marks = ",".join("?" * len(some))
            out += [_person(r) for r in self.db.execute(f"SELECT * FROM person WHERE id IN ({marks})", some)]
        return out

    def people(self, programme: str, phone: str) -> list[dict]:
        return [
            _person(r)
            for r in self.db.execute(
                "SELECT * FROM person WHERE phone=? AND programme=? ORDER BY added_at, id",
                (normalise_phone(phone), programme),
            )
        ]

    def phones_of_people(self, programme: str, details: list[str], words: str) -> set[str]:
        """The numbers of this programme's people with these words in one of these details."""
        if not details:
            return set()
        marks = ",".join("?" * len(details))
        rows = self.db.execute(
            f"""SELECT DISTINCT phone FROM person, json_each(person.details) d
                 WHERE programme=? AND d.key IN ({marks}) AND instr(lower(d.value), lower(?)) > 0""",
            (programme, *details, words),
        )
        return {r[0] for r in rows}

    def people_with(self, programme: str, detail: str, value: str) -> list[dict]:
        """This programme's people with this detail (an MR number), upper or lower case."""
        return [
            _person(r)
            for r in self.db.execute(
                "SELECT * FROM person WHERE programme=? AND lower(json_extract(details, ?)) = lower(?)",
                (programme, f"$.{detail}", value),
            )
        ]


def _person(r) -> dict:
    return {
        "id": r["id"],
        "programme": r["programme"],
        "phone": r["phone"],
        "values": json.loads(r["details"]),
        "added_by": r["added_by"],
        "added_at": r["added_at"],
    }
