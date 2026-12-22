"""Patients of programmes other than paediatrics (diabetes), registered at the desk, and the case
number every case gets (src/shalamar/programmes.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _new_id, _now, normalise_phone


class Patients(Connection):
    def add_patient(
        self, phone: str, programme: str, name: str, mr: str, *, by: str = "", verified: bool = False
    ) -> dict:
        pid = _new_id()
        self.db.execute(
            """INSERT INTO patient (id, phone, programme, name, mr, verified_at, created_at, created_by)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                pid,
                normalise_phone(phone),
                programme,
                name.strip(),
                mr.strip(),
                _now() if verified else None,
                _now(),
                by,
            ),
        )
        self.db.commit()
        return self.patient(pid) or {}

    def patient(self, patient_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM patient WHERE id=?", (patient_id,)).fetchone()
        return dict(r) if r else None

    def patients_for(self, phone: str, programme: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM patient WHERE phone=?", [normalise_phone(phone)]
        if programme:
            q += " AND programme=?"
            args.append(programme)
        return [dict(r) for r in self.db.execute(q + " ORDER BY created_at", args)]

    def patient_with_mr(self, programme: str, mr: str) -> dict | None:
        r = self.db.execute(
            "SELECT * FROM patient WHERE programme=? AND lower(mr)=lower(?)", (programme, mr.strip())
        ).fetchone()
        return dict(r) if r else None

    def update_patient(self, patient_id: str, **fields) -> None:
        allowed = {"name", "mr", "otp_hash", "otp_expires_at", "verified_at", "phone"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if sets:
            self.db.execute(
                f"UPDATE patient SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), patient_id)
            )
            self.db.commit()

    def remove_patient(self, patient_id: str) -> None:
        self.db.execute("DELETE FROM patient WHERE id=?", (patient_id,))
        self.db.commit()

    def case_numbers(self, programme: str, refs: list[str]) -> dict[str, int]:
        """The case number of each case, given now to any that has none, in the order listed
        (oldest first): numbers are never reused or changed."""
        have = {
            r[0]: r[1] for r in self.db.execute("SELECT ref, number FROM case_number WHERE programme=?", (programme,))
        }
        new = [ref for ref in dict.fromkeys(refs) if ref not in have]
        if new:
            with self.db:
                top = self.db.execute(
                    "SELECT COALESCE(MAX(number), 0) FROM case_number WHERE programme=?", (programme,)
                ).fetchone()[0]
                for i, ref in enumerate(new, top + 1):
                    self.db.execute(
                        "INSERT OR IGNORE INTO case_number (programme, ref, number) VALUES (?,?,?)", (programme, ref, i)
                    )
                    have[ref] = i
        return {ref: have[ref] for ref in refs}
