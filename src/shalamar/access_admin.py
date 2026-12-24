"""
The Roles and permissions page (administrators): see who can do what, and change it.

The live set is versioned in the database (permissions.py, store.access_policy); the agreed set
is config/access.yaml. A change is previewed first (who gains or loses what, and anything that
would stop it being saved), then saved as a new version with a note, and recorded in the Audit
Log. What is checked before saving (permissions.problems):

  - the set is valid: every permission and role it names exists (permissions.parse)
  - the administrator saving it keeps access to this page
  - at least one active account keeps access to this page
  - no role an active account holds is removed (give them another role first)

The permissions themselves (what the code checks) are fixed in permissions.PERMISSIONS: only who
has them changes here.
"""

from __future__ import annotations

from typing import Any

from shalamar import permissions
from shalamar.permissions import PolicyError

MAX_NOTE = 300


def _held(staff: list[dict]) -> dict[str, int]:
    """How many active accounts hold each role."""
    out: dict[str, int] = {}
    for s in staff:
        if s.get("active"):
            for rid in permissions.role_list(s["role"]):
                out[rid] = out.get(rid, 0) + 1
    return out


def view(store) -> dict[str, Any]:
    pol = permissions.policy()
    latest = store.access_policy()
    return {
        "policy": pol.model_dump(mode="json"),
        "permissions": [{"id": k, **p._asdict()} for k, p in permissions.PERMISSIONS.items()],
        "version": latest["version"] if latest else 0,
        "changed_by": latest["changed_by"] if latest else "",
        "changed_at": latest["changed_at"] if latest else None,
        "source": "saved" if latest else "agreed",
        "held": _held(store.staff_list()),
    }


def preview(store, editor: dict, data: dict) -> dict[str, Any]:
    """What saving `data` would change, and anything that stops it. Saves nothing."""
    try:
        new = permissions.parse(data)
    except PolicyError as exc:
        return {"valid": False, "problems": str(exc).splitlines(), "changes": []}
    staff = store.staff_list()
    return {
        "valid": True,
        "problems": permissions.problems(new, staff, editor),
        "changes": permissions.changes(permissions.policy(), new, staff),
    }


def _names(ids: list[str]) -> str:
    return ", ".join(permissions.PERMISSIONS[i].name for i in ids)


def _summary(changes: list[dict]) -> str:
    parts = []
    for c in changes:
        bits = []
        if c["status"] != "changed":
            bits.append(c["status"])
        if c["gains"]:
            bits.append("gains " + _names(c["gains"]))
        if c["loses"]:
            bits.append("loses " + _names(c["loses"]))
        parts.append(f"{c['who']}: {'; '.join(bits)}")
    return " | ".join(parts) or "no change in who can do what"


def save(store, editor: dict, data: dict, note: str) -> dict[str, Any]:
    note = " ".join((note or "").split())
    if not note:
        return {"error": "Say why who can do what is changing."}
    if len(note) > MAX_NOTE:
        return {"error": f"Keep the note under {MAX_NOTE} characters."}
    p = preview(store, editor, data)
    if not p["valid"] or p["problems"]:
        return {"error": " ".join(p["problems"])}
    new = permissions.parse(data)
    version = store.save_access_policy(permissions.dump(new), by=editor["name"], note=note)
    store.audit(
        "access_changed",
        detail=f"version {version}: {note}. {_summary(p['changes'])} by {editor['username']}",
        actor=editor["username"],
    )
    return {"ok": True, **view(store)}


def reset(store, editor: dict, note: str) -> dict[str, Any]:
    """Back to the agreed set (config/access.yaml), saved as a new version."""
    return save(store, editor, permissions.agreed().model_dump(mode="json"), note or "Default configuration restored")


def history(store) -> list[dict]:
    return store.access_policy_history()
