"""Assessments and what was found in each: the clinical record, kept in full."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from shalamar.store.base import _new_id, _now
from shalamar_paediatrics.store.base import Assessment, Part


class Assessments(Part):
    def start_assessment(self, child_id: str, questions_version: str | None = None) -> Assessment:
        aid = _new_id()
        started = _now()
        self.db.execute(
            "INSERT INTO assessment (id, child_id, started_at, questions_version) VALUES (?,?,?,?)",
            (aid, child_id, started, questions_version),
        )
        self.db.commit()
        return Assessment(id=aid, child_id=child_id, started_at=started)

    def questions_version(self, assessment_id: str) -> str | None:
        """Which version of the questions this check was started with (Engine.questions_version)."""
        r = self.db.execute("SELECT questions_version FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return r["questions_version"] if r else None

    def move_assessment(self, assessment_id: str, child_id: str) -> None:
        """Put a finished check on a different child (bots/paediatrics/src/shalamar_paediatrics/staff/movecase.py).

        Only the one column moves. The answers, the result, the conversation and the
        check-ins all hang off the assessment, so they travel with it and nothing has to be
        copied; and the move itself is written to the Audit Log by the caller, never here,
        so a move can never happen without a record of it.
        """
        self.db.execute("UPDATE assessment SET child_id=? WHERE id=?", (child_id, assessment_id))
        self.db.commit()

    def record_fact(self, assessment_id: str, name: str, value: Any, source: str, evidence: str = "") -> None:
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

    # ---- one check, or every check, as the staff pages and the study read them ----------------
    def assessment(self, assessment_id: str) -> sqlite3.Row | None:
        """One check as it is kept, or None once its family is removed."""
        row: sqlite3.Row | None = self.db.execute("SELECT * FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return row

    def assessment_ids(self) -> list[str]:
        """Every check, in the order they started."""
        return [r[0] for r in self.db.execute("SELECT id FROM assessment ORDER BY started_at, id")]

    def latest_assessments(self, limit: int) -> list[sqlite3.Row]:
        """The newest checks for the case list, each with its child's name and how many answers it has."""
        return self.db.execute(
            """SELECT a.id, a.child_id, a.started_at, a.completed_at, a.colour, a.state,
                      c.label, c.household_id,
                      (SELECT COUNT(*) FROM fact f WHERE f.assessment_id = a.id) AS answers
                 FROM assessment a
                 JOIN child c ON c.id = a.child_id
                ORDER BY a.started_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()

    def study_assessments(self) -> list[sqlite3.Row]:
        """Every check for the study's file, oldest first, with its child's household."""
        return self.db.execute(
            """SELECT a.id, a.child_id, a.started_at, a.completed_at, a.colour, a.state, a.rules_version,
                      c.household_id
                 FROM assessment a JOIN child c ON c.id = a.child_id
                ORDER BY a.started_at, a.id"""
        ).fetchall()

    def answers(self, assessment_id: str) -> list[sqlite3.Row]:
        """The check's answers in the order they were given: name, value (as JSON), source, evidence, recorded_at."""
        return self.db.execute(
            """SELECT name, value, source, evidence, recorded_at FROM fact
                WHERE assessment_id=? ORDER BY recorded_at, rowid""",
            (assessment_id,),
        ).fetchall()

    def facts(self, assessment_id: str) -> dict[str, Any]:
        """What is known in this check so far, by the sign's name."""
        rows = self.db.execute("SELECT name, value FROM fact WHERE assessment_id=?", (assessment_id,))
        return {r["name"]: json.loads(r["value"]) for r in rows}

    def findings(self, assessment_id: str) -> list[str]:
        """The names of what the rules found."""
        rows = self.db.execute("SELECT name FROM finding WHERE assessment_id=?", (assessment_id,))
        return [r["name"] for r in rows]

    def parent_words(self, assessment_id: str) -> str:
        row = self.db.execute("SELECT parent_words FROM assessment WHERE id=?", (assessment_id,)).fetchone()
        return row["parent_words"] if row else ""

    def sources(self, assessment_id: str) -> dict[str, Any]:
        """How each fact in this assessment was obtained."""
        return {
            r["name"]: r["source"]
            for r in self.db.execute("SELECT name, source FROM fact WHERE assessment_id=?", (assessment_id,))
        }

    def complete_assessment(self, assessment_id: str, result: Any, rules_version: str | None = None) -> None:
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

    def last_answer(self, assessment_id: str) -> dict[str, Any] | None:
        """The most recent answer the family gave in this assessment - not
        the age carried from the record, not what a reading answered by itself,
        and not the vaccine question."""
        r = self.db.execute(
            """SELECT name, value, source FROM fact WHERE assessment_id=?
                 AND source NOT IN ('carried', 'from_reading') AND name NOT LIKE 'immunisation%'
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
        longer in progress, kept as it was for the record. One that had given a result, and was
        reopened to change an answer, keeps that result."""
        self.db.execute(
            """UPDATE assessment SET state = CASE WHEN completed_at IS NULL THEN 'abandoned' ELSE 'complete' END
                WHERE id=? AND state='active'""",
            (assessment_id,),
        )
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
                    facts=self.facts(r["id"]),
                )
            )
        return out
