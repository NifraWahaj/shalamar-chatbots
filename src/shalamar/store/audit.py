"""The Audit Log: every entry chained to the one before, so a change shows.

It keeps IDs only (Nifra, 22 Dec 2026): the family an entry is about (its household id, never its
phone number), the child's id, the case's id, the staff member. What an entry says about the family
in words (a name before and after a correction, an MR number, the number before a change, a
medicine, a doctor's note, the parent's own words) goes in the family's own history
(family_history), deleted with the family; the entry holds only "history:<id>" in its place, and
the Audit Log page shows the words from there (src/shalamar/audit_log.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from shalamar.store.base import (
    Connection,
    _actor_from,
    _now,
    audit_hash,
    identity,
    normalise_phone,
)


class Audit(Connection):
    def recent_audit(self, limit: int = 500) -> list[dict]:
        rows = self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def audit(
        self,
        action: str,
        *,
        channel="",
        sender_id="",
        subject="",
        detail="",
        actor="",
        family="",
        words="",
        home="",
    ) -> None:
        """Who touched which record, when. Standard for a clinical system,
        and the thing that makes any access claim checkable after the fact.

        Each entry is chained to the one before (see audit_hash), so changing or
        deleting an entry afterwards breaks the chain and verify_audit finds it. The
        staff pages and the bot write here from separate processes: the write lock
        is taken before the last fingerprint is read, so two entries cannot both
        follow the same one.

        `sender_id` (a phone number) is turned into the family it belongs to, and is not kept; a
        number that belongs to no family is not kept either. `words` (what this entry says about
        the family in words) go in the family's history, and `detail` holds "{words}" where they
        belong ("history:<id>" once written); with no family to keep them, they are left out.
        `home`: the household whose history keeps the words when the entry names no family (a
        chatbot's store gives the household of who the entry is about: a child's)."""
        actor = actor or _actor_from(detail)
        family = family or self.family_of(channel, sender_id)
        db = self.db
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        # Whose history the words go in: the family the entry is about, else its subject's family.
        home = family or home
        kept = self.keep_words(home, action, words, subject=subject or "", commit=False) if words and home else ""
        if "{words}" in detail:
            detail = detail.replace("{words}", kept).strip()
        elif kept:
            detail = f"{kept} {detail}".strip()
        last = db.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else ""
        row = {
            "at": _now(),
            "channel": channel,
            "sender_id": "",
            "action": action,
            "subject": subject or "",
            "detail": detail,
            "actor": actor,
            "family": family,
        }
        db.execute(
            """INSERT INTO audit (at, channel, sender_id, action, subject, detail, actor, family, prev_hash, hash)
               VALUES (:at,:channel,:sender_id,:action,:subject,:detail,:actor,:family,:prev,:hash)""",
            dict(row, prev=prev, hash=audit_hash(prev, row)),
        )
        db.commit()

    def audit_viewed(
        self,
        actor: str,
        case_ref: str,
        *,
        channel="",
        sender_id="",
        subject="",
        minutes: int = 30,
        action: str = "case_viewed",
    ) -> bool:
        """A staff member opened a case (or, with another `action`, a page). Recorded once per person per
        case every half hour: the case page refreshes itself every few seconds."""
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        seen = self.db.execute(
            "SELECT 1 FROM audit WHERE action=? AND actor=? AND detail=? AND at>=? LIMIT 1",
            (action, actor, case_ref, since),
        ).fetchone()
        if seen:
            return False
        self.audit(action, channel=channel, sender_id=sender_id, subject=subject, detail=case_ref, actor=actor)
        return True

    def audit_about(self, action: str, ref: str) -> list[dict]:
        """This action's entries about one record (their detail starts with its id), oldest first:
        `at`, `detail` and `actor`."""
        prefix = f"{ref} "
        rows = self.db.execute(
            "SELECT at, detail, actor FROM audit WHERE action=? AND substr(detail, 1, ?) = ? ORDER BY id",
            (action, len(prefix), prefix),
        ).fetchall()
        return [dict(r) for r in rows]

    def audit_last(self, action: str, details: list[str]) -> dict[str, str]:
        """When each of these details was last recorded with this action ({detail: at})."""
        if not details:
            return {}
        marks = ",".join("?" * len(details))
        rows = self.db.execute(
            f"SELECT detail, MAX(at) FROM audit WHERE action=? AND detail IN ({marks}) GROUP BY detail",
            (action, *details),
        )
        return {r[0]: r[1] for r in rows}

    def audit_family_opened(self, actor: str, phone: str, minutes: int = 30) -> None:
        """A staff member opened a family in the Patient Registry. Recorded once per person per
        family every half hour, as opening a case is: the page refreshes itself."""
        since = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        seen = self.db.execute(
            "SELECT 1 FROM audit WHERE action='family_opened' AND actor=? AND family=? AND at>=? LIMIT 1",
            (actor, self.family_of("phone", phone), since),
        ).fetchone()
        if seen is None:
            self.audit("family_opened", sender_id=phone, actor=actor)

    def family_of(self, channel: str, sender_id: str) -> str:
        """The family (household id) a number or web sender belongs to, or "" (none, never made
        here: an unregistered number is not given one)."""
        if not sender_id:
            return ""
        r = self.db.execute(
            "SELECT household_id FROM household_phone WHERE phone=?", (normalise_phone(sender_id),)
        ).fetchone()
        if r is None and channel:
            r = self.db.execute(
                "SELECT id FROM household WHERE channel=? AND sender_id=?", (identity(channel, sender_id))
            ).fetchone()
        return r[0] if r else ""

    def keep_words(self, household: str, action: str, words: str, *, subject: str = "", commit: bool = True) -> str:
        """Words about a family, kept in its own history (deleted with it): "history:<id>", to
        keep in their place."""
        cur = self.db.execute(
            "INSERT INTO family_history (household_id, subject, action, words, at) VALUES (?,?,?,?,?)",
            (household, subject, action, words, _now()),
        )
        if commit:
            self.db.commit()
        return f"history:{cur.lastrowid}"

    def history_words(self, ids: list[int]) -> dict[int, str]:
        """What these family-history rows say; a row deleted with its family is not there."""
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        return {r[0]: r[1] for r in self.db.execute(f"SELECT id, words FROM family_history WHERE id IN ({marks})", ids)}

    def verify_audit(self) -> dict:
        """Walk the chain from the first entry. Returns how many entries were
        checked and, if the chain breaks, the first entry that does not match."""
        prev, n = "", 0
        for r in self.db.execute("SELECT * FROM audit ORDER BY id"):
            row = {k: r[k] for k in ("at", "channel", "sender_id", "action", "subject", "detail", "actor", "family")}
            if r["prev_hash"] != prev or r["hash"] != audit_hash(prev, row):
                return {"ok": False, "checked": n, "broken_at": r["id"], "at": r["at"]}
            prev, n = r["hash"], n + 1
        return {"ok": True, "checked": n, "head": prev}

    def rechain_audit(self) -> None:
        """Fingerprint every entry again, in order. Only for setting the chain up on an
        existing database. Never part of normal running."""
        prev = ""
        for r in self.db.execute("SELECT * FROM audit ORDER BY id").fetchall():
            row = {k: r[k] for k in ("at", "channel", "sender_id", "action", "subject", "detail", "actor", "family")}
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
