"""The children in each family, as staff registered them or parents told us."""

from __future__ import annotations

import sqlite3

from shalamar.store.base import _new_id, _now, _written
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.store.base import Child, Part


class Children(Part):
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

    # ---- a family removed, or its number corrected (store/households.py) ------------------------
    def forget_family(self, homes: list[str], phones: list[str]) -> dict:
        """Its records of these households and numbers, deleted (not committed: the platform
        commits the whole removal); what went, for the platform's own rows and the Audit Log."""
        db = self.db
        q = ",".join("?" * len(homes)) or "''"
        ph = ",".join("?" * len(phones)) or "''"
        kids = [r[0] for r in db.execute(f"SELECT id FROM child WHERE household_id IN ({q})", homes)]
        k = ",".join("?" * len(kids)) or "''"
        visits = [r[0] for r in db.execute(f"SELECT id FROM assessment WHERE child_id IN ({k})", kids)]
        a = ",".join("?" * len(visits)) or "''"
        for sql, args in [
            (f"DELETE FROM fact WHERE assessment_id IN ({a})", visits),
            (f"DELETE FROM finding WHERE assessment_id IN ({a})", visits),
            (f"DELETE FROM doctor_review WHERE assessment_id IN ({a})", visits),
            (
                f"DELETE FROM medicine_prompt WHERE course_id IN (SELECT id FROM medicine_course WHERE child_id IN ({k}))",
                kids,
            ),
            (f"DELETE FROM medicine_course WHERE child_id IN ({k})", kids),
            (f"DELETE FROM assessment WHERE id IN ({a})", visits),
            (f"DELETE FROM child WHERE id IN ({k})", kids),
            # Each child's further MR numbers and links (their own codes are the platform's).
            (f"DELETE FROM child_mr WHERE child_id IN ({k})", kids),
            (f"DELETE FROM child_link WHERE child_id IN ({k}) OR same_as IN ({k})", kids + kids),
            (f"DELETE FROM conversation WHERE sender_id IN ({ph})", phones),
            (f"DELETE FROM checkin WHERE sender_id IN ({ph})", phones),
            # The families' web app: signed out, no more notifications.
            (f"DELETE FROM family_session WHERE phone IN ({ph})", phones),
            (f"DELETE FROM push_subscription WHERE phone IN ({ph})", phones),
        ]:
            db.execute(sql, args)
        return {
            "counts": {"children": len(kids), "assessments": len(visits)},
            # For the Audit Log's entry: how many of what were removed, in the platform's wording.
            "counted": [(len(kids), "child", "children"), (len(visits), "assessment", "")],
            "subjects": kids,
            "codes": [(PROGRAMME, kid) for kid in kids],
            "cases": visits,
        }

    def renumber_family(self, old: str, new: str) -> None:
        """Its records moved from the old number to the corrected one (not committed). Web app
        sessions and notifications are deleted: they may be whoever had the wrong number's."""
        for table in ("family_session", "push_subscription"):
            self.db.execute(f"DELETE FROM {table} WHERE phone=?", (old,))
        for table in ("checkin", "conversation", "medicine_course"):
            self.db.execute(f"UPDATE {table} SET sender_id=? WHERE sender_id=?", (new, old))
