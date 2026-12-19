"""Each child's own sign-in code, further MR numbers, and duplicates linked (src/shalamar/child_codes.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _now


class ChildCodes(Connection):
    def set_child_code(self, child_id: str, otp_hash: str, otp_expires_at: str, by: str = "") -> None:
        """A new code for the child; an earlier one stops working, and the child is offered
        again only once the new one is sent (a lost or new phone)."""
        self.db.execute(
            """INSERT INTO child_access (child_id, otp_hash, otp_expires_at, verified_at, issued_by, issued_at)
               VALUES (?,?,?,NULL,?,?)
               ON CONFLICT(child_id) DO UPDATE SET
                 otp_hash=excluded.otp_hash, otp_expires_at=excluded.otp_expires_at, verified_at=NULL,
                 issued_by=excluded.issued_by, issued_at=excluded.issued_at""",
            (child_id, otp_hash, otp_expires_at, by, _now()),
        )
        self.db.commit()

    def child_access(self, child_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM child_access WHERE child_id=?", (child_id,)).fetchone()
        return dict(r) if r else None

    def accept_child_code(self, child_id: str) -> None:
        """The child's code was right: the family can check this child for the whole pilot."""
        self.db.execute(
            "UPDATE child_access SET verified_at=?, otp_hash=NULL, otp_expires_at=NULL WHERE child_id=?",
            (_now(), child_id),
        )
        self.db.commit()

    def child_usable(self, child_id: str) -> bool:
        """A child the family may check: their own code was accepted. There is no family code."""
        row = self.child_access(child_id)
        return row is not None and bool(row.get("verified_at"))

    def child_mrs(self, child_id: str) -> list[str]:
        """The further MR numbers for a child, in the order they were added."""
        return [
            r[0] for r in self.db.execute("SELECT mr FROM child_mr WHERE child_id=? ORDER BY added_at", (child_id,))
        ]

    def add_child_mr(self, child_id: str, mr: str, by: str = "") -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO child_mr (child_id, mr, added_by, added_at) VALUES (?,?,?,?)",
            (child_id, mr, by, _now()),
        )
        self.db.commit()

    def remove_child_mr(self, child_id: str, mr: str) -> bool:
        cur = self.db.execute("DELETE FROM child_mr WHERE child_id=? AND lower(mr)=lower(?)", (child_id, mr))
        self.db.commit()
        return cur.rowcount > 0

    def child_with_mr(self, mr: str) -> str | None:
        """The child who has this MR number, first or further, if any."""
        r = self.db.execute("SELECT id FROM child WHERE lower(emr_id)=lower(?)", (mr,)).fetchone()
        if r is None:
            r = self.db.execute("SELECT child_id FROM child_mr WHERE lower(mr)=lower(?)", (mr,)).fetchone()
        return r[0] if r else None

    def link_child(self, child_id: str, same_as: str, by: str = "") -> None:
        self.db.execute(
            """INSERT INTO child_link (child_id, same_as, linked_by, linked_at) VALUES (?,?,?,?)
               ON CONFLICT(child_id) DO UPDATE SET same_as=excluded.same_as,
                 linked_by=excluded.linked_by, linked_at=excluded.linked_at""",
            (child_id, same_as, by, _now()),
        )
        self.db.commit()

    def unlink_child(self, child_id: str) -> bool:
        cur = self.db.execute("DELETE FROM child_link WHERE child_id=?", (child_id,))
        self.db.commit()
        return cur.rowcount > 0

    def child_same_as(self, child_id: str) -> str | None:
        r = self.db.execute("SELECT same_as FROM child_link WHERE child_id=?", (child_id,)).fetchone()
        return r[0] if r else None
