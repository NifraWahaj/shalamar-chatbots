"""The Audit Log: every entry chained to the one before, so a change shows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from shalamar.store.base import (
    Connection,
    _actor_from,
    _now,
    audit_hash,
)


class Audit(Connection):
    def recent_audit(self, limit: int = 500) -> list[dict]:
        rows = self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def audit(self, action: str, *, channel="", sender_id="", child_id="", detail="", actor="") -> None:
        """Who touched which record, when. Standard for a clinical system,
        and the thing that makes any access claim checkable after the fact.

        Each entry is chained to the one before (see audit_hash), so changing or
        deleting an entry afterwards breaks the chain and verify_audit finds it. The
        staff pages and the bot write here from separate processes: the write lock
        is taken before the last fingerprint is read, so two entries cannot both
        follow the same one."""
        actor = actor or _actor_from(detail)
        db = self.db
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else ""
        row = {
            "at": _now(),
            "channel": channel,
            "sender_id": sender_id,
            "action": action,
            "child_id": child_id,
            "detail": detail,
            "actor": actor,
        }
        db.execute(
            """INSERT INTO audit (at, channel, sender_id, action, child_id, detail, actor, prev_hash, hash)
               VALUES (:at,:channel,:sender_id,:action,:child_id,:detail,:actor,:prev,:hash)""",
            dict(row, prev=prev, hash=audit_hash(prev, row)),
        )
        db.commit()

    def audit_viewed(
        self,
        actor: str,
        assessment_id: str,
        *,
        channel="",
        sender_id="",
        child_id="",
        minutes: int = 30,
        action: str = "case_viewed",
    ) -> bool:
        """A staff member opened a case (`action` "diabetes_case_viewed" for a diabetes one).
        Recorded once per person per case every half hour: the case page refreshes itself every
        few seconds."""
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        seen = self.db.execute(
            "SELECT 1 FROM audit WHERE action=? AND actor=? AND detail=? AND at>=? LIMIT 1",
            (action, actor, assessment_id, since),
        ).fetchone()
        if seen:
            return False
        self.audit(action, channel=channel, sender_id=sender_id, child_id=child_id, detail=assessment_id, actor=actor)
        return True

    def verify_audit(self) -> dict:
        """Walk the chain from the first entry. Returns how many entries were
        checked and, if the chain breaks, the first entry that does not match."""
        prev, n = "", 0
        for r in self.db.execute("SELECT * FROM audit ORDER BY id"):
            row = {k: r[k] for k in ("at", "channel", "sender_id", "action", "child_id", "detail", "actor")}
            if r["prev_hash"] != prev or r["hash"] != audit_hash(prev, row):
                return {"ok": False, "checked": n, "broken_at": r["id"], "at": r["at"]}
            prev, n = r["hash"], n + 1
        return {"ok": True, "checked": n, "head": prev}

    def rechain_audit(self) -> None:
        """Fingerprint every entry again, in order. Only for setting the chain up on an
        existing database. Never part of normal running."""
        prev = ""
        for r in self.db.execute("SELECT * FROM audit ORDER BY id").fetchall():
            row = {k: r[k] for k in ("at", "channel", "sender_id", "action", "child_id", "detail", "actor")}
            h = audit_hash(prev, row)
            self.db.execute("UPDATE audit SET prev_hash=?, hash=? WHERE id=?", (prev, h, r["id"]))
            prev = h
        self.db.commit()

    def audit_between(self, start: str | None, end: str | None, limit: int = 5000) -> list[dict]:
        """Entries newest first, optionally from one date to another (inclusive)."""
        q, args = "SELECT * FROM audit WHERE 1=1", []
        if start:
            q += " AND at >= ?"
            args.append(start)
        if end:
            q += " AND at < ?"
            args.append(end)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(str(limit))
        return [dict(r) for r in self.db.execute(q, args).fetchall()]
