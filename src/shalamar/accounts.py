"""
Signing staff in and out, and managing staff accounts.

Kept apart from the web server so it can be tested directly, and so a
single sign-on from Shalamar could replace `login` without touching pages.
"""

from __future__ import annotations

from typing import Any

from shalamar import auth, permissions, programmes, roles


def allowed(user: dict, permission: str) -> bool:
    """Whether this staff member has the permission (src/shalamar/permissions.py), as their roles give
    it in config/access.yaml. Every page and action asks this."""
    return permissions.has(user, permission)


def _public(staff: dict | None) -> dict | None:
    """What the pages may see about a staff member - never the hash."""
    if not staff:
        return None
    return {
        "id": staff["id"],
        "username": staff["username"],
        "name": staff["name"],
        "roles": permissions.role_list(staff["role"]),
        "role_titles": roles.role_titles(staff["role"]),
        "active": bool(staff["active"]),
        "last_login": staff.get("last_login"),
        "created_at": staff.get("created_at"),
        "locked": bool(staff.get("locked_until")) and auth.is_locked(staff),
        # The programmes ticked for them, and whether a role gives them every one (programmes.of_staff).
        "programmes": programmes.parse(staff.get("programmes") or ""),
        "every_programme": permissions.has(staff, "all_programmes"),
        **roles.describe(staff.get("job_title", "")),
    }


def login(store, username: str, password: str) -> tuple[str | None, dict | None, str | None]:
    """Returns (token, staff, error). One message for every failure, so the
    page does not reveal which usernames exist."""
    generic = "Wrong username or password."
    staff = store.staff_by_username(username)
    if staff is None or not staff["active"]:
        auth.check_password(password, auth.hash_password("x"))  # same time either way
        store.audit("login_failed", detail=(username or "")[:40])
        return None, None, generic
    if auth.is_locked(staff):
        store.audit("login_locked", detail=staff["username"], actor=staff["username"])
        return None, None, f"Too many attempts. Try again in {auth.LOCK_MINUTES} minutes."
    if not auth.check_password(password, staff["password_hash"]):
        failures = staff["failures"] + 1
        locked = auth.lock_until() if failures >= auth.MAX_FAILURES else None
        store.update_staff(staff["id"], failures=0 if locked else failures, locked_until=locked)
        store.audit("login_failed", detail=staff["username"], actor=staff["username"])
        return None, None, generic
    token = auth.new_token()
    store.add_session(auth.hash_token(token), staff["id"], auth.idle_expiry())
    store.update_staff(staff["id"], failures=0, locked_until=None, last_login=auth.stamp())
    store.audit("login", detail=staff["username"], actor=staff["username"])
    return token, _public(staff), None


def current(store, token: str | None) -> dict | None:
    """The signed-in staff member for a session token, or None. Each use
    pushes the idle timeout back."""
    if not token:
        return None
    th = auth.hash_token(token)
    sess = store.session(th)
    if sess is None:
        return None
    if auth.expired(sess["expires_at"]):
        store.end_session(th)
        return None
    staff = store.staff_by_id(sess["staff_id"])
    if staff is None or not staff["active"]:
        store.end_session(th)
        return None
    store.touch_session(th, auth.idle_expiry())
    return _public(staff)


def logout(store, token: str | None) -> None:
    if token:
        sess = store.session(auth.hash_token(token))
        if sess:
            who = store.staff_by_id(sess["staff_id"])
            store.audit("logout", detail=who["username"] if who else "", actor=who["username"] if who else "")
        store.end_session(auth.hash_token(token))


# ----------------------------------------------------------------------
# Managing staff (admin only - checked by the caller)
# ----------------------------------------------------------------------


def list_staff(store) -> list[dict]:
    return [p for s in store.staff_list() if (p := _public(s)) is not None]


def _blind_problem(chosen: list[str], name: str) -> str | None:
    """A blind assessor may not also hold a role that shows the chatbot's result (permissions.py)."""
    return permissions.blind_problem(permissions.policy().permissions(chosen), (name or "This person").strip())


def _clean_roles(chosen: list[str]) -> list[str]:
    return list(dict.fromkeys(r.strip() for r in chosen or [] if r and r.strip()))


def create(
    store,
    by: dict,
    username: str,
    name: str,
    chosen: list[str],
    password: str,
    *,
    job_title: str = "",
    works_in: list[str],
) -> dict:
    username = (username or "").strip().lower()
    if not username or not username.replace(".", "").replace("_", "").isalnum():
        return {"error": "Username may use letters, numbers, dots and underscores."}
    if not (name or "").strip():
        return {"error": "Enter the staff member's name."}
    chosen = _clean_roles(chosen)
    if not roles.valid_roles(chosen):
        return {"error": "Choose at least one role."}
    if problem := _blind_problem(chosen, name):
        return {"error": problem}
    if not roles.valid_job_title(job_title or ""):
        return {"error": "Choose a job title from the list."}
    if store.staff_by_username(username):
        return {"error": "This username is already in use."}
    problem = auth.password_problem(password)
    if problem:
        return {"error": problem}
    areas = programmes.parse(",".join(works_in))
    if not areas:
        return {"error": "Choose at least one programme."}
    staff = store.add_staff(
        username,
        name,
        ",".join(chosen),
        auth.hash_password(password),
        by=by["username"],
        job_title=job_title or "",
        programmes=",".join(areas),
    )
    store.audit(
        "staff_added",
        detail=f"{username} as {', '.join(roles.role_titles(chosen))} ({', '.join(areas)}) by {by['username']}"
        + (f" (job title: {roles.describe(job_title)['job_title_name']})" if job_title else ""),
    )
    return {"ok": True, "staff": _public(staff)}


def change(
    store,
    by: dict,
    staff_id: str,
    *,
    chosen: list[str] | None = None,
    active: bool | None = None,
    password: str | None = None,
    job_title: str | None = None,
    works_in: list[str] | None = None,
) -> dict:
    target = store.staff_by_id(staff_id)
    if target is None:
        return {"error": "Staff member not found."}
    # Separation of duties: nobody changes their own roles or programmes, or switches themselves off.
    if target["id"] == by["id"] and (active is False or chosen is not None or works_in is not None):
        return {"error": "You cannot change your own roles or programmes, or deactivate your own account."}
    fields: dict[str, Any] = {}
    if chosen is not None:
        chosen = _clean_roles(chosen)
        if not roles.valid_roles(chosen):
            return {"error": "Choose at least one role."}
        if problem := _blind_problem(chosen, target["name"]):
            return {"error": problem}
        fields["role"] = ",".join(chosen)
    if job_title is not None:
        if not roles.valid_job_title(job_title):
            return {"error": "Choose a job title from the list."}
        fields["job_title"] = job_title
    if works_in is not None:
        areas = programmes.parse(",".join(works_in))
        if not areas:
            return {"error": "Choose at least one programme."}
        fields["programmes"] = ",".join(areas)
    if active is not None:
        fields["active"] = int(active)
    if password is not None:
        problem = auth.password_problem(password)
        if problem:
            return {"error": problem}
        fields.update(password_hash=auth.hash_password(password), failures=0, locked_until=None)
    store.update_staff(staff_id, **fields)
    if active is False or password is not None:
        store.end_sessions_for(staff_id)  # take effect now, not at next expiry
    # What changed, from what to what (never the password itself).
    what = []
    if "role" in fields and fields["role"] != target["role"]:
        what.append(
            f"roles {', '.join(roles.role_titles(target['role'])) or 'none'} to {', '.join(roles.role_titles(fields['role']))}"
        )
    if active is not None and int(active) != int(target["active"]):
        what.append("switched on" if active else "switched off")
    if "job_title" in fields and fields["job_title"] != (target.get("job_title") or ""):

        def title(j):
            return roles.describe(j)["job_title_name"] or "no job title"

        what.append(f"job title {title(target.get('job_title', ''))} to {title(fields['job_title'])}")
    if "programmes" in fields and fields["programmes"] != (target.get("programmes") or ""):
        what.append(f"programmes {target.get('programmes') or 'none'} to {fields['programmes']}")
    if password is not None:
        what.append("password reset")
    store.audit(
        "staff_changed",
        detail=f"{target['username']}: {', '.join(what) or 'no change'} by {by['username']}",
        actor=by["username"],
    )
    return {"ok": True, "staff": _public(store.staff_by_id(staff_id))}
