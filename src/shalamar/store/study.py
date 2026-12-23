"""Every chatbot's research study (src/shalamar/study.py): what doctors entered on its cases, and the
code each patient has in its case data."""

from __future__ import annotations

from shalamar.store.base import Connection, _now


class Study(Connection):
    def doctor_finding(self, programme: str, case_ref: str) -> dict | None:
        """The doctor's own triage and findings on a case, or None."""
        r = self.db.execute(
            "SELECT * FROM doctor_finding WHERE programme=? AND case_ref=?", (programme, case_ref)
        ).fetchone()
        return dict(r) if r else None

    def set_doctor_finding(
        self,
        programme: str,
        case_ref: str,
        *,
        household: str,
        outcome: str | None,
        findings: str,
        hospital: str | None,
        by: str,
    ) -> None:
        self.db.execute(
            """INSERT INTO doctor_finding (programme, case_ref, household_id, outcome, findings, hospital, by_name, at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(programme, case_ref) DO UPDATE SET household_id=excluded.household_id,
                 outcome=excluded.outcome, findings=excluded.findings, hospital=excluded.hospital,
                 by_name=excluded.by_name, at=excluded.at""",
            (programme, case_ref, household, outcome, findings, hospital, by, _now()),
        )
        self.db.commit()

    def study_codes(self, programme: str, subjects: list[tuple[str, str]]) -> dict[str, int]:
        """The study number of each patient (their id, and their household), given now, in this order,
        to any that has none. One whose family was removed is not given again (`forget_phone`)."""
        have = {
            r[0]: r[1]
            for r in self.db.execute(
                "SELECT subject, number FROM study_code WHERE programme=? AND subject IS NOT NULL", (programme,)
            )
        }
        new = {subject: home for subject, home in subjects if subject not in have}
        with self.db:
            top = self.db.execute(
                "SELECT COALESCE(MAX(number), 0) FROM study_code WHERE programme=?", (programme,)
            ).fetchone()[0]
            for number, (subject, home) in enumerate(new.items(), top + 1):
                self.db.execute(
                    "INSERT INTO study_code (programme, number, subject, household_id) VALUES (?,?,?,?)",
                    (programme, number, subject, home),
                )
                have[subject] = number
        return have
