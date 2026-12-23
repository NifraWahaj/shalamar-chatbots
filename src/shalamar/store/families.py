"""Households, children and what parents tell us about them; a family's numbers."""

from __future__ import annotations

import sqlite3

from shalamar.store.base import (
    Child,
    Connection,
    _new_id,
    _now,
    _written,
    identity,
    normalise_phone,
)


class Families(Connection):
    def household_for(self, channel: str, sender_id: str) -> str:
        channel, sender_id = identity(channel, sender_id)
        if channel == "phone":
            linked = self.db.execute("SELECT household_id FROM household_phone WHERE phone=?", (sender_id,)).fetchone()
            if linked:
                return linked["household_id"]
        row = self.db.execute(
            "SELECT id FROM household WHERE channel=? AND sender_id=?",
            (channel, sender_id),
        ).fetchone()
        if row:
            return row["id"]
        hid = _new_id()
        self.db.execute(
            "INSERT INTO household (id, channel, sender_id, created_at) VALUES (?,?,?,?)",
            (hid, channel, sender_id, _now()),
        )
        self.db.commit()
        return hid

    def children(self, household_id: str) -> list[Child]:
        """The family's children."""
        rows = self.db.execute(
            "SELECT * FROM child WHERE household_id=? ORDER BY created_at", (household_id,)
        ).fetchall()
        return [self._child(r) for r in rows]

    def add_child(
        self, household_id: str, label: str, *, dob=None, age_months=None, emr_id=None, source: str = "parent"
    ) -> Child:
        cid = _new_id()
        self.db.execute(
            """INSERT INTO child (id, household_id, label, dob, age_months_recorded,
                                  age_recorded_at, emr_id, source, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                cid,
                household_id,
                label,
                dob,
                age_months,
                _now() if age_months is not None else None,
                emr_id,
                source,
                _now(),
            ),
        )
        self.db.commit()
        return _written(self.get_child(cid))

    def register_child(self, household_id: str, label: str, *, dob: str, emr_id: str | None = None) -> Child:
        """A child Shalamar has on record. Registering the same child again
        (same MR number, or same name in the family) updates them rather
        than adding a second copy."""
        row = None
        if emr_id:
            row = self.db.execute(
                "SELECT id FROM child WHERE household_id=? AND emr_id=?", (household_id, emr_id)
            ).fetchone()
        if row is None:
            row = self.db.execute(
                "SELECT id FROM child WHERE household_id=? AND lower(label)=lower(?)",
                (household_id, label),
            ).fetchone()
        if row is None:
            return self.add_child(household_id, label, dob=dob, emr_id=emr_id, source="registered")
        self.db.execute(
            """UPDATE child SET label=?, dob=?, emr_id=COALESCE(?, emr_id), source='registered',
                 age_months_recorded=NULL, age_recorded_at=NULL WHERE id=?""",
            (label, dob, emr_id, row["id"]),
        )
        self.db.commit()
        return _written(self.get_child(row["id"]))

    def edit_child(self, child_id: str, label: str, dob: str, emr_id: str | None) -> None:
        """Correct a child's record: a misspelt name, a wrong date of birth."""
        self.db.execute(
            """UPDATE child SET label=?, dob=?, emr_id=?, source='registered',
                 age_months_recorded=NULL, age_recorded_at=NULL WHERE id=?""",
            (label, dob, emr_id, child_id),
        )
        self.db.commit()

    def forget_phone(self, phone: str) -> dict:
        """Remove one family and everything about them: every number's
        registration, the children, assessments, answers, messages. The audit
        log keeps its entries. Callers back up first."""
        db = self.db
        phone = normalise_phone(phone)
        linked = db.execute("SELECT household_id FROM household_phone WHERE phone=?", (phone,)).fetchone()
        homes = [r[0] for r in db.execute("SELECT id FROM household WHERE sender_id=?", (phone,))]
        if linked and linked[0] not in homes:
            homes.append(linked[0])
        q0 = ",".join("?" * len(homes)) or "''"
        phones = sorted(
            {phone}
            | {r[0] for r in db.execute(f"SELECT phone FROM household_phone WHERE household_id IN ({q0})", homes)}
        )
        ph = ",".join("?" * len(phones))
        q = ",".join("?" * len(homes)) or "''"
        kids = [r[0] for r in db.execute(f"SELECT id FROM child WHERE household_id IN ({q})", homes)]
        k = ",".join("?" * len(kids)) or "''"
        visits = [r[0] for r in db.execute(f"SELECT id FROM assessment WHERE child_id IN ({k})", kids)]
        a = ",".join("?" * len(visits)) or "''"
        msgs = db.execute(f"SELECT COUNT(*) FROM message WHERE sender_id IN ({ph})", phones).fetchone()[0]
        for sql, args in [
            (f"DELETE FROM fact WHERE assessment_id IN ({a})", visits),
            (f"DELETE FROM finding WHERE assessment_id IN ({a})", visits),
            (f"DELETE FROM doctor_review WHERE assessment_id IN ({a})", visits),
            (f"DELETE FROM case_assignment WHERE assessment_id IN ({a})", visits),
            (
                f"DELETE FROM medicine_prompt WHERE course_id IN (SELECT id FROM medicine_course WHERE child_id IN ({k}))",
                kids,
            ),
            (f"DELETE FROM medicine_course WHERE child_id IN ({k})", kids),
            (f"DELETE FROM alert WHERE sender_id IN ({ph}) OR child_id IN ({k})", phones + kids),
            (f"DELETE FROM unavailable_notice WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM assessment WHERE id IN ({a})", visits),
            (f"DELETE FROM child WHERE id IN ({k})", kids),
            # Each child's own code (kept with every programme's: 0005), further MR numbers and links.
            (f"DELETE FROM access_code WHERE programme='paediatrics' AND subject IN ({k})", kids),
            (f"DELETE FROM access_code WHERE phone IN ({ph})", phones),
            (f"DELETE FROM child_mr WHERE child_id IN ({k})", kids),
            (f"DELETE FROM child_link WHERE child_id IN ({k}) OR same_as IN ({k})", kids + kids),
            # Which hospital announcements reached them (0009_announcements).
            (f"DELETE FROM announcement_delivery WHERE phone IN ({ph})", phones),
            (f"DELETE FROM family_language WHERE phone IN ({ph})", phones),
            (f"DELETE FROM hold WHERE household_id IN ({q})", homes),
            # What the family's Audit Log entries said in words (0006): the entries keep only IDs.
            (f"DELETE FROM family_history WHERE household_id IN ({q})", homes),
            # Which chatbot the number was talking to (src/shalamar/router.py).
            (f"DELETE FROM route WHERE phone IN ({ph})", phones),
            (f"DELETE FROM household WHERE id IN ({q})", homes),
            (f"DELETE FROM message WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM conversation WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM outbox WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM checkin WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM doctor_chat WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM enrolment WHERE phone IN ({ph})", phones),
            (f"DELETE FROM consent WHERE phone IN ({ph})", phones),
            (f"DELETE FROM signup WHERE phone IN ({ph})", phones),
            (f"DELETE FROM household_phone WHERE phone IN ({ph})", phones),
            # The web app (src/shalamar/family_app.py): signed out, no more notifications; and
            # the wrong-code counts for these numbers.
            (f"DELETE FROM family_session WHERE phone IN ({ph})", phones),
            (f"DELETE FROM family_signin WHERE phone IN ({ph})", phones),
            (f"DELETE FROM push_subscription WHERE phone IN ({ph})", phones),
        ]:
            db.execute(sql, args)
        db.commit()
        return {"children": len(kids), "assessments": len(visits), "messages": msgs, "numbers": len(phones)}

    def change_phone(self, old: str, new: str) -> bool:
        """Correct one wrong digit in a family's number, keeping everything else.

        One digit typed wrong at registration sends every code to a stranger and leaves the
        real family unreachable, and without this the only remedy would be to remove the family
        and register them again, losing the children and their history. The children were
        entered by staff against an MR number and belong to the family whatever number reaches
        them, so the number moves and the records stay.

        Everything keyed on the number moves with it. The audit log deliberately does not: it
        is an append-only chain of hashes, and rewriting an entry would break every hash after
        it, so the old number stays in the history and a `family_number_changed` entry says
        where it went. Sessions, sign-ins and push subscriptions are not moved but deleted:
        they may belong to whoever actually had the wrong number.

        False if the new number is already registered - the caller checks first, this is the
        guard that makes it true.
        """
        db, old, new = self.db, normalise_phone(old), normalise_phone(new)
        if old == new or db.execute("SELECT 1 FROM enrolment WHERE phone=?", (new,)).fetchone():
            return False
        if not db.execute("SELECT 1 FROM enrolment WHERE phone=?", (old,)).fetchone():
            return False
        for table in ("family_session", "family_signin", "push_subscription"):
            db.execute(f"DELETE FROM {table} WHERE phone=?", (old,))
        # A code kept for the old number stays unusable (its hash names the old number), as before.
        for table in (
            "announcement_delivery",
            "enrolment",
            "family_language",
            "household_phone",
            "consent",
            "access_code",
        ):
            db.execute(f"UPDATE {table} SET phone=? WHERE phone=?", (new, old))
        for table in (
            "alert",
            "checkin",
            "conversation",
            "doctor_chat",
            "household",
            "medicine_course",
            "message",
            "outbox",
            "unavailable_notice",
        ):
            db.execute(f"UPDATE {table} SET sender_id=? WHERE sender_id=?", (new, old))
        db.commit()
        return True

    def get_child(self, child_id: str) -> Child | None:
        row = self.db.execute("SELECT * FROM child WHERE id=?", (child_id,)).fetchone()
        return self._child(row) if row else None

    @staticmethod
    def _child(r: sqlite3.Row) -> Child:
        return Child(
            id=r["id"],
            household_id=r["household_id"],
            label=r["label"],
            dob=r["dob"],
            age_months_recorded=r["age_months_recorded"],
            age_recorded_at=r["age_recorded_at"],
            emr_id=r["emr_id"],
            # A sqlite3.Row: `in r` would look through its values, so the column names are
            # checked with r.keys() (a database from before these columns existed).
            source=r["source"] if "source" in r.keys() else "parent",  # noqa: SIM118
        )

    def link_phone(self, phone: str, household_id: str, relation: str = "") -> None:
        self.db.execute(
            """INSERT INTO household_phone (phone, household_id, relation, created_at) VALUES (?,?,?,?)
               ON CONFLICT(phone) DO UPDATE SET household_id=excluded.household_id,
                 relation=excluded.relation""",
            (normalise_phone(phone), household_id, relation, _now()),
        )
        self.db.commit()

    def family_phones(self, household_id: str) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT phone, relation FROM household_phone WHERE household_id=? ORDER BY created_at, phone",
                (household_id,),
            )
        ]

    def relation_of(self, phone: str) -> str:
        r = self.db.execute("SELECT relation FROM household_phone WHERE phone=?", (normalise_phone(phone),)).fetchone()
        return r["relation"] if r else ""
