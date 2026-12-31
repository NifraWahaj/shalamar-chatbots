"""Every chatbot's research study (src/shalamar/study.py): what doctors entered on its cases."""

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
        by_username: str = "",
    ) -> None:
        self.db.execute(
            """INSERT INTO doctor_finding
                 (programme, case_ref, household_id, outcome, findings, hospital, by_name, by_username, at)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(programme, case_ref) DO UPDATE SET household_id=excluded.household_id,
                 outcome=excluded.outcome, findings=excluded.findings, hospital=excluded.hospital,
                 by_name=excluded.by_name, by_username=excluded.by_username, at=excluded.at""",
            (programme, case_ref, household, outcome, findings, hospital, by, by_username, _now()),
        )
        self.db.commit()
