"""Assessments and what was found in each: the clinical record, kept in full."""

from __future__ import annotations

import json

from shalamar.store.base import _new_id, _now
from shalamar_paediatrics.store.base import Assessment, Part


class Assessments(Part):
    def start_assessment(self, child_id: str) -> Assessment:
        aid = _new_id()
        started = _now()
        self.db.execute(
            "INSERT INTO assessment (id, child_id, started_at) VALUES (?,?,?)",
            (aid, child_id, started),
        )
        self.db.commit()
        return Assessment(id=aid, child_id=child_id, started_at=started)

    def move_assessment(self, assessment_id: str, child_id: str) -> None:
        """Put a finished check on a different child (bots/paediatrics/src/shalamar_paediatrics/movecase.py).

        Only the one column moves. The answers, the result, the conversation and the
        check-ins all hang off the assessment, so they travel with it and nothing has to be
        copied; and the move itself is written to the Audit Log by the caller, never here,
        so a move can never happen without a record of it.
        """
        self.db.execute("UPDATE assessment SET child_id=? WHERE id=?", (child_id, assessment_id))
        self.db.commit()

    def record_fact(self, assessment_id: str, name: str, value, source: str, evidence: str = "") -> None:
        self.db.execute(
            """INSERT INTO fact (assessment_id, name, value, source, evidence, recorded_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(assessment_id, name)
               DO UPDATE SET value=excluded.value, source=excluded.source,
                             evidence=excluded.evidence, recorded_at=excluded.recorded_at""",
            (assessment_id, name, json.dumps(value), source, evidence, _now()),
        )
        self.db.commit()

    def add_parent_words(self, assessment_id: str, text: str) -> None:
        """The parent's own words in answer to the opening question (the presenting complaint). Recorded
        only: they never change the result. A second message (after "I can only help with ...")
        is added on a new line."""
        self.db.execute(
            """UPDATE assessment SET parent_words = CASE WHEN parent_words = '' THEN ?
                                                     ELSE parent_words || char(10) || ? END
               WHERE id=?""",
            (text, text, assessment_id),
        )
        self.db.commit()

    def parent_words(self, assessment_id: str) -> str:
        row = self.db.execute("SELECT parent_words FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return row["parent_words"] if row else ""

    def doctor_review(self, assessment_id: str) -> dict | None:
        """The doctor's own triage and findings for the case, or None."""
        row = self.db.execute("SELECT * FROM doctor_review WHERE assessment_id=?", (assessment_id,)).fetchone()
        return dict(row) if row else None

    def set_doctor_review(
        self, assessment_id: str, colour: str | None, findings: str, by: str, outcome: str | None = None
    ) -> None:
        self.db.execute(
            """INSERT INTO doctor_review (assessment_id, colour, findings, by_name, at, outcome)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(assessment_id) DO UPDATE SET colour=excluded.colour, findings=excluded.findings,
                                                      by_name=excluded.by_name, at=excluded.at,
                                                      outcome=excluded.outcome""",
            (assessment_id, colour, findings, by, _now(), outcome),
        )
        self.db.commit()

    def sources(self, assessment_id: str) -> dict:
        """How each fact in this assessment was obtained."""
        return {
            r["name"]: r["source"]
            for r in self.db.execute("SELECT name, source FROM fact WHERE assessment_id=?", (assessment_id,))
        }

    def complete_assessment(self, assessment_id: str, result, rules_version: str | None = None) -> None:
        # An assessment can be completed again after a parent corrects an
        # answer; replace its findings rather than adding a second set.
        self.db.execute("DELETE FROM finding WHERE assessment_id=?", (assessment_id,))
        self.db.execute(
            """UPDATE assessment SET completed_at=?, colour=?, action=?,
                                     escalated=?, state='complete', rules_version=? WHERE id=?""",
            (_now(), result.colour, result.action, int(result.escalated), rules_version, assessment_id),
        )
        self.db.executemany(
            """INSERT INTO finding (assessment_id, name, colour, certain, reason,
                                     confidence, weak_signs)
               VALUES (?,?,?,?,?,?,?)""",
            [
                (
                    assessment_id,
                    f.name,
                    f.colour,
                    int(f.certain),
                    f.reason or "",
                    getattr(f, "confidence", 1.0),
                    ",".join(getattr(f, "weak_signs", [])),
                )
                for f in result.findings
            ],
        )
        self.db.commit()

    def last_answer(self, assessment_id: str) -> dict | None:
        """The most recent answer the family gave in this assessment - not
        the age carried from the record, and not the vaccine question."""
        r = self.db.execute(
            """SELECT name, value, source FROM fact WHERE assessment_id=?
                 AND source != 'carried' AND name NOT LIKE 'immunisation%'
               ORDER BY recorded_at DESC, rowid DESC LIMIT 1""",
            (assessment_id,),
        ).fetchone()
        return {"name": r["name"], "value": json.loads(r["value"]), "source": r["source"]} if r else None

    def remove_fact(self, assessment_id: str, name: str) -> None:
        self.db.execute("DELETE FROM fact WHERE assessment_id=? AND name=?", (assessment_id, name))
        self.db.commit()

    def assessment_active(self, assessment_id: str) -> bool:
        """Whether this assessment is still under way (not finished, not abandoned)."""
        r = self.db.execute("SELECT state FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return bool(r) and r["state"] == "active"

    def abandon_assessment(self, assessment_id: str) -> None:
        """An unfinished assessment the family chose not to carry on with ("Start again"): no
        longer in progress, kept as it was for the record."""
        self.db.execute("UPDATE assessment SET state='abandoned' WHERE id=? AND state='active'", (assessment_id,))
        self.db.commit()

    def reopen_assessment(self, assessment_id: str) -> str | None:
        """Make a finished assessment active again. Returns the outcome it
        had, so a changed recommendation can be flagged as one."""
        r = self.db.execute("SELECT colour FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        self.db.execute("UPDATE assessment SET state='active' WHERE id=?", (assessment_id,))
        self.db.commit()
        return r["colour"] if r else None

    def outcome_before(self, assessment_id: str) -> str | None:
        r = self.db.execute("SELECT colour FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return r["colour"] if r else None

    def history(self, child_id: str, limit: int = 10) -> list[Assessment]:
        rows = self.db.execute(
            """SELECT * FROM assessment WHERE child_id=? AND state='complete'
               ORDER BY started_at DESC LIMIT ?""",
            (child_id, limit),
        ).fetchall()
        out = []
        for r in rows:
            facts = {
                f["name"]: json.loads(f["value"])
                for f in self.db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (r["id"],))
            }
            out.append(
                Assessment(
                    id=r["id"],
                    child_id=r["child_id"],
                    started_at=r["started_at"],
                    completed_at=r["completed_at"],
                    colour=r["colour"],
                    action=r["action"],
                    escalated=bool(r["escalated"]),
                    state=r["state"],
                    facts=facts,
                )
            )
        return out
