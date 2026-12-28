"""Staff accounts, their sessions, and the alerts they receive."""

from __future__ import annotations

from shalamar.store.base import (
    Connection,
    _new_id,
    _now,
    _written,
)

# Faults of a chatbot itself, that administrators are told of as well as its staff. None is about a
# family.
SYSTEM_ALERTS = ("bot_left_out", "round_slow", "round_failed")


class Staff(Connection):
    def add_staff(
        self,
        username: str,
        name: str,
        role: str,
        password_hash: str,
        by: str = "",
        job_title: str = "",
        *,
        programmes: str,
    ) -> dict:
        sid = _new_id()
        self.db.execute(
            """INSERT INTO staff (id, username, name, role, password_hash, created_at, created_by, job_title,
                                  programmes)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (sid, username.strip().lower(), name.strip(), role, password_hash, _now(), by, job_title or "", programmes),
        )
        self.db.commit()
        return _written(self.staff_by_id(sid))

    def staff_by_username(self, username: str) -> dict | None:
        r = self.db.execute("SELECT * FROM staff WHERE username=?", ((username or "").strip().lower(),)).fetchone()
        return dict(r) if r else None

    def staff_by_id(self, staff_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM staff WHERE id=?", (staff_id,)).fetchone()
        return dict(r) if r else None

    def staff_list(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM staff ORDER BY active DESC, name")]

    def update_staff(self, staff_id: str, **fields) -> None:
        allowed = {
            "name",
            "role",
            "password_hash",
            "active",
            "failures",
            "locked_until",
            "last_login",
            "job_title",
            "programmes",
        }
        sets = {k: v for k, v in fields.items() if k in allowed}
        if not sets:
            return
        self.db.execute(f"UPDATE staff SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), staff_id))
        self.db.commit()

    def add_session(self, token_hash: str, staff_id: str, expires_at: str) -> None:
        self.db.execute(
            "INSERT INTO session (token_hash, staff_id, created_at, expires_at) VALUES (?,?,?,?)",
            (token_hash, staff_id, _now(), expires_at),
        )
        self.db.commit()

    def session(self, token_hash: str) -> dict | None:
        r = self.db.execute("SELECT * FROM session WHERE token_hash=?", (token_hash,)).fetchone()
        return dict(r) if r else None

    def touch_session(self, token_hash: str, expires_at: str) -> None:
        self.db.execute("UPDATE session SET expires_at=? WHERE token_hash=?", (expires_at, token_hash))
        self.db.commit()

    def end_session(self, token_hash: str) -> None:
        self.db.execute("DELETE FROM session WHERE token_hash=?", (token_hash,))
        self.db.commit()

    def end_sessions_for(self, staff_id: str) -> None:
        self.db.execute("DELETE FROM session WHERE staff_id=?", (staff_id,))
        self.db.commit()

    def add_alert(
        self,
        kind: str,
        title: str,
        *,
        level: str = "warn",
        detail: str = "",
        subject: str | None = None,
        sender_id: str = "",
        key: str | None = None,
        for_role: str = "",
        for_staff: str = "",
        programme: str,
        case_ref: str | None = None,
    ) -> bool:
        """Raise an alert, for the staff of `programme` (every alert names one, or "" with a
        `for_role`). `key` stops the same thing being raised twice. `for_role` shows it only to
        administrators ('admin') or to registry staff ('registry'); `for_staff` (a staff id) to that person only.
        `case_ref`: the case it is about, as its chatbot names it; `subject`: who (a chatbot's own:
        the paediatric chatbot's child)."""
        cur = self.db.execute(
            """INSERT OR IGNORE INTO alert (at, kind, level, title, detail, subject,
                                            sender_id, key, for_role, for_staff, programme, case_ref)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                _now(),
                kind,
                level,
                title,
                detail,
                subject,
                sender_id,
                key,
                for_role,
                for_staff,
                programme,
                case_ref,
            ),
        )
        self.db.commit()
        if save := self.db.save:  # kept if it is urgent, even when the rest is not (Router._saved)
            save.alerts.append(
                {
                    "kind": kind, "title": title, "level": level, "detail": detail, "subject": subject,
                    "sender_id": sender_id, "key": key, "for_role": for_role, "for_staff": for_staff,
                    "programme": programme, "case_ref": case_ref,
                }
            )  # fmt: skip
        return cur.rowcount > 0

    @staticmethod
    def _alert_scope(
        clinical: bool,
        admin: bool,
        registry: bool,
        staff_id: str | None = None,
        programmes: set[str] | None = None,
    ) -> tuple[str, list]:
        """Which alerts a person sees. `clinical`: their programmes' (when `programmes` is given) and
        those addressed to them by id (when `staff_id` is given). `admin`: the system's, whatever the
        programme: some name none, and a chatbot that was left out may not be a known one.
        `registry`: those about a number no chatbot is known for."""
        seen: list[str] = []
        args: list[str] = []
        if clinical:
            mine = "for_role = ''"
            if staff_id is not None:
                mine += " AND (for_staff = '' OR for_staff = ?)"
                args.append(staff_id)
            if programmes is not None:
                mine += f" AND programme IN ({','.join('?' * len(programmes)) or 'NULL'})"
                args.extend(sorted(programmes))
            seen.append(f"({mine})")
        if admin:
            seen.append(f"(for_role = 'admin' OR kind IN ({','.join('?' * len(SYSTEM_ALERTS))}))")
            args.extend(SYSTEM_ALERTS)
        if registry:
            seen.append("for_role = 'registry'")
        return f" AND ({' OR '.join(seen) or '0'})", args

    def alerts(
        self,
        limit: int = 60,
        *,
        clinical: bool = True,
        admin: bool = True,
        registry: bool = True,
        staff_id: str | None = None,
        programmes: set[str] | None = None,
    ) -> list[dict]:
        scope, args = self._alert_scope(clinical, admin, registry, staff_id, programmes)
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT * FROM alert WHERE 1=1" + scope + " ORDER BY id DESC LIMIT ?", (*args, limit)
            )
        ]

    def unseen_alerts(
        self,
        *,
        clinical: bool = True,
        admin: bool = True,
        registry: bool = True,
        staff_id: str | None = None,
        programmes: set[str] | None = None,
    ) -> int:
        scope, args = self._alert_scope(clinical, admin, registry, staff_id, programmes)
        return self.db.execute("SELECT COUNT(*) FROM alert WHERE seen_at IS NULL" + scope, args).fetchone()[0]

    def mark_alerts_seen(
        self,
        by: str,
        alert_id: int | None = None,
        *,
        clinical: bool = True,
        admin: bool = True,
        registry: bool = True,
        staff_id: str | None = None,
        programmes: set[str] | None = None,
    ) -> int:
        scope, extra = self._alert_scope(clinical, admin, registry, staff_id, programmes)
        q, args = "UPDATE alert SET seen_at=?, seen_by=? WHERE seen_at IS NULL" + scope, [_now(), by, *extra]
        if alert_id is not None:
            q += " AND id=?"
            args.append(alert_id)
        cur = self.db.execute(q, args)
        self.db.commit()
        return cur.rowcount

    # -- who can do what, in versions (permissions.py; the Roles and permissions page) ---------
    def access_policy(self) -> dict | None:
        """The latest saved permission set, or None while the agreed file is in use."""
        r = self.db.execute("SELECT * FROM access_policy ORDER BY version DESC LIMIT 1").fetchone()
        return dict(r) if r else None

    def access_policy_version(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(version), 0) FROM access_policy").fetchone()[0]

    def save_access_policy(self, policy_json: str, by: str, note: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO access_policy (policy, changed_by, changed_at, note) VALUES (?,?,?,?)",
            (policy_json, by, _now(), note),
        )
        self.db.commit()
        return int(cur.lastrowid or 0)

    def access_policy_history(self, limit: int = 50) -> list[dict]:
        return [
            dict(r)
            for r in self.db.execute(
                "SELECT version, changed_by, changed_at, note FROM access_policy ORDER BY version DESC LIMIT ?",
                (limit,),
            )
        ]
