"""The keys Shalamar's own system signs its requests with (src/shalamar/api_key.py)."""

from __future__ import annotations

from shalamar.store.base import Connection, _new_id, _now


class ApiKeys(Connection):
    def add_api_key(self, name: str, key_hash: str, by: str = "") -> str:
        key_id = _new_id()
        self.db.execute(
            "INSERT INTO api_key (id, name, key_hash, created_by, created_at) VALUES (?,?,?,?,?)",
            (key_id, name, key_hash, by, _now()),
        )
        self.db.commit()
        return key_id

    def api_key_by_hash(self, key_hash: str) -> dict | None:
        """The live key with this hash, if any. A revoked key is not found at all."""
        r = self.db.execute("SELECT * FROM api_key WHERE key_hash=? AND revoked_at IS NULL", (key_hash,)).fetchone()
        return dict(r) if r else None

    def api_keys(self) -> list[dict]:
        """Every key ever made, newest first, revoked ones included. Never the key itself."""
        return [dict(r) for r in self.db.execute("SELECT * FROM api_key ORDER BY created_at DESC")]

    def revoke_api_key(self, key_id: str) -> bool:
        cur = self.db.execute("UPDATE api_key SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (_now(), key_id))
        self.db.commit()
        return cur.rowcount > 0

    def api_key_used(self, key_id: str) -> None:
        self.db.execute("UPDATE api_key SET last_used_at=? WHERE id=?", (_now(), key_id))
        self.db.commit()
