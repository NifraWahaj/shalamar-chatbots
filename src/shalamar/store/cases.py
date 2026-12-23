"""Who is looking after a case (src/shalamar/assign.py)."""

from __future__ import annotations

from shalamar.store.base import (
    Connection,
    _now,
    _written,
)


class Cases(Connection):
    def assignment(self, case_ref: str) -> dict | None:
        r = self.db.execute("SELECT * FROM case_assignment WHERE case_ref=?", (case_ref,)).fetchone()
        return dict(r) if r else None

    def assignments(self) -> dict[str, dict]:
        return {r["case_ref"]: dict(r) for r in self.db.execute("SELECT * FROM case_assignment")}

    def set_assignment(self, case_ref: str, **fields) -> dict:
        """Create or update the case's row with these fields."""
        allowed = {
            "assignee_id",
            "assignee_name",
            "status",
            "assigned_by",
            "assigned_at",
            "escalated_from",
            "reviewed_by",
            "reviewed_at",
            "note",
        }
        fields = {k: v for k, v in fields.items() if k in allowed}
        if self.assignment(case_ref) is None:
            fields.setdefault("assigned_at", _now())
            cols = ["case_ref", *fields]
            self.db.execute(
                f"INSERT INTO case_assignment ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                (case_ref, *fields.values()),
            )
        elif fields:
            self.db.execute(
                f"UPDATE case_assignment SET {', '.join(k + '=?' for k in fields)} WHERE case_ref=?",
                (*fields.values(), case_ref),
            )
        self.db.commit()
        return _written(self.assignment(case_ref))
