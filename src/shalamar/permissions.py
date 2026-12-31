"""
What each staff member may do: named permissions, each guarding a page or an action, given to
roles in config/access.yaml. A person holds one or more roles; what they may do is everything
their roles give. Job titles (with department and seniority) say who someone is and which roles
they start with; they give nothing themselves.

The code only ever asks `has(user, "permission")`, never about a role or a job title, so a
permission can move from one role to another without touching a single check. The file is
checked when it is read (`load`): a permission or role it names that does not exist stops the
server from starting, rather than quietly giving or taking away access.

    ACCESS_CONFIG=/path/to/access.yaml   another file (a deployment's own), instead of config/
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from shalamar import settings


class Permission(NamedTuple):
    """One thing an account may do, as Roles and permissions shows it."""

    group: str
    name: str
    description: str


CASES, REGISTRY, PROGRAMME, ADMINISTRATION, GENERAL = (
    "Triage Cases",
    "Patient Registry",
    "Programme",
    "Administration",
    "General",
)

# Every permission the code checks, in the order the page lists them. A new page or action adds its
# permission here, then config/access.yaml gives it to whoever should have it.
PERMISSIONS: dict[str, Permission] = {
    "view_cases": Permission(CASES, "View Cases", "Open triage cases and their conversations."),
    "act_on_cases": Permission(
        CASES, "Manage Cases", "Stop or resume the chatbot for a family, message them, and send a check-in early."
    ),
    "take_cases": Permission(CASES, "Take Case", "Take responsibility for a case."),
    "review_cases": Permission(CASES, "Review Case", "Mark a case as reviewed."),
    "record_findings": Permission(
        CASES,
        "Clinician Assessment",
        "Record and edit their own clinician assessments, without seeing the chatbot's result.",
    ),
    "move_case": Permission(CASES, "Reassign Case", "Move a completed case to another child in the same family."),
    "prescribe_medicine": Permission(
        CASES, "Manage Medication", "Record prescribed medication and send dose reminders."
    ),
    "see_alerts": Permission(CASES, "Clinical Alerts", "Receive alerts about families and their cases."),
    "use_registry": Permission(
        REGISTRY, "Register Families", "Register families, correct their details, and issue access codes."
    ),
    "correct_number": Permission(REGISTRY, "Correct Phone Number", "Change a family's registered phone number."),
    "remove_family": Permission(REGISTRY, "Delete Family Records", "Delete a family and all its records on request."),
    "pause_chatbot": Permission(PROGRAMME, "Pause Chatbot", "Pause or resume a chatbot for all families."),
    "send_announcements": Permission(PROGRAMME, "Send Announcements", "Send hospital announcements to families."),
    "withdraw_family": Permission(
        PROGRAMME, "Withdraw from Study", "Withdraw a family from the study at their request."
    ),
    "all_programmes": Permission(
        ADMINISTRATION, "Access All Programmes", "Work in every programme, including any added later."
    ),
    "manage_staff": Permission(ADMINISTRATION, "Manage Staff Accounts", "Create, change, and disable accounts."),
    "manage_access": Permission(ADMINISTRATION, "Manage Roles", "Add roles and change their permissions."),
    "see_system_details": Permission(ADMINISTRATION, "View System Health", "See the result of each system check."),
    "see_admin_alerts": Permission(ADMINISTRATION, "System Alerts", "Receive alerts about the chatbot service."),
    "read_audit": Permission(ADMINISTRATION, "View Audit Log", "See who did what, and when."),
    "view_training": Permission(GENERAL, "View Help", "Open the staff guide."),
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _known(grants: list[str], where: str) -> None:
    unknown = sorted(set(grants) - set(PERMISSIONS))
    if unknown:
        raise ValueError(f"{where}: no such permission {', '.join(unknown)}")


class Role(_Strict):
    title: str
    description: str
    grants: list[str] = Field(default_factory=list)


class JobTitle(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    title: str
    short: str
    department: str
    rank: int = Field(ge=1, description="Seniority in the department, 1 the most senior.")
    roles: list[str] = Field(description="The roles someone with this job title starts with.")


class Policy(_Strict):
    roles: dict[str, Role]
    departments: dict[str, str] = Field(default_factory=dict)
    job_titles: list[JobTitle] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Policy:
        if not self.roles:
            raise ValueError("roles: at least one")
        for rid, r in self.roles.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]*", rid):
                raise ValueError(f"role {rid}: the id is lower-case letters, digits and _")
            if not r.title.strip():
                raise ValueError(f"role {rid}: give it a name")
            _known(r.grants, f"role {rid}")
        ids = [j.id for j in self.job_titles]
        if dupes := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"job_titles: {', '.join(dupes)} more than once")
        for j in self.job_titles:
            if j.department not in self.departments:
                raise ValueError(f"job title {j.id}: no such department {j.department}")
            if missing := sorted(set(j.roles) - set(self.roles)):
                raise ValueError(f"job title {j.id}: no such role {', '.join(missing)}")
        return self

    # ---- what the rest of the code asks -------------------------------------------------

    def job_title(self, job_id: str) -> JobTitle | None:
        return next((j for j in self.job_titles if j.id == job_id), None)

    def permissions(self, roles: list[str] | str) -> frozenset[str]:
        """Everything these roles give together."""
        out: set[str] = set()
        for rid in role_list(roles):
            if r := self.roles.get(rid):
                out |= set(r.grants)
        return frozenset(out)


def roles_of(user: dict) -> list[str]:
    """A signed-in user's roles (`roles`, a list) or a stored account's (`role`, comma-separated)."""
    return role_list(user["roles"] if "roles" in user else user.get("role", ""))


def role_list(roles: list[str] | str | None) -> list[str]:
    """An account's roles: stored as "doctor,system_admin"."""
    if isinstance(roles, list):
        return [r for r in roles if r]
    return [r for r in (roles or "").split(",") if r]


# What shows a chatbot's result. Whoever records blind triage (record_findings) may hold none of
# these, or the doctor would see the chatbot's colour before giving their own (the Shalamar IRB's
# letter of 29.12.2026: "without access to the chatbot's recommendation").
SHOWS_RESULTS = ("view_cases", "see_alerts", "read_audit")


def unblinding(granted: frozenset[str] | set[str]) -> list[str]:
    """The permissions in `granted` that would let a blind assessor see the chatbot's result: none
    unless it holds record_findings."""
    if "record_findings" not in granted:
        return []
    return [p for p in SHOWS_RESULTS if p in granted]


def blind_problem(granted: frozenset[str] | set[str], who: str) -> str | None:
    """Why `who` may not hold these permissions together, or None."""
    if clash := unblinding(granted):
        names = ", ".join(PERMISSIONS[p].name for p in clash)
        return (
            f"{who} cannot have {PERMISSIONS['record_findings'].name} together with {names}: "
            "a clinician assessor must not see the chatbot's result."
        )
    return None


class PolicyError(Exception):
    """config/access.yaml is not valid: the message says where and why."""


def load(path: Path | str | None = None) -> Policy:
    path = Path(path or settings.get().access_config)
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Policy.model_validate(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise PolicyError(f"{path}: {exc}") from exc
    except ValidationError as exc:
        lines = [f"{'.'.join(str(x) for x in e['loc']) or 'file'}: {e['msg']}" for e in exc.errors()]
        raise PolicyError(f"{path} is not valid:\n  " + "\n  ".join(lines)) from exc


# ---- the live set: the latest version administrators saved, or the agreed file ---------------
#
# The file (config/access.yaml) is the agreed starting set. Administrators change the live set on
# the Roles and permissions page; each save is a new version in the database (store.access_policy),
# read here whenever it changes. The staff pages' server binds its store (web.create_app); with
# none bound (tests, tools), the file is used.

_store: Any = None
_live: tuple[int, Policy] | None = None


@cache
def agreed() -> Policy:
    """The agreed set: config/access.yaml (or ACCESS_CONFIG), read once."""
    return load()


def bind(store: Any) -> None:
    """Read the live set from this store's database (the staff pages' server)."""
    global _store, _live
    _store, _live = store, None


def unbind() -> None:
    global _store, _live
    _store, _live = None, None


def policy() -> Policy:
    """The set in use: the latest saved version, or the agreed file if none was ever saved."""
    global _live
    if _store is None:
        return agreed()
    version = _store.access_policy_version()
    if version == 0:
        return agreed()
    if _live is None or _live[0] != version:
        row = _store.access_policy()
        _live = (version, Policy.model_validate(json.loads(row["policy"])))
    return _live[1]


# ---- changing it (the Roles and permissions page) -----------------------------------------


def parse(data: dict) -> Policy:
    """A proposed set, checked as the file is: every name must exist."""
    try:
        return Policy.model_validate(data)
    except ValidationError as exc:
        lines = [f"{'.'.join(str(x) for x in e['loc']) or 'set'}: {e['msg']}" for e in exc.errors()]
        raise PolicyError("\n".join(lines)) from exc


def problems(new: Policy, staff: list[dict], editor: dict) -> list[str]:
    """Why a proposed set may not be saved: what would lock people out or orphan an account."""
    out = []
    keep = PERMISSIONS["manage_access"].name
    if "manage_access" not in new.permissions(roles_of(editor)):
        out.append(f"You would lose access to this page: keep {keep} for one of your roles.")
    active = [s for s in staff if s.get("active")]
    if not any("manage_access" in new.permissions(s["role"]) for s in active):
        out.append(f"At least one active account must keep {keep}.")
    for s in active:
        if missing := [r for r in role_list(s["role"]) if r not in new.roles]:
            out.append(f"{s['name']} holds the role {', '.join(missing)}: give them another role before removing it.")
    for r in new.roles.values():
        if problem := blind_problem(set(r.grants), f"The role {r.title}"):
            out.append(problem)
    for s in active:
        if len(role_list(s["role"])) > 1 and (problem := blind_problem(new.permissions(s["role"]), s["name"])):
            out.append(problem)
    return out


def changes(old: Policy, new: Policy, staff: list[dict]) -> list[dict]:
    """Who gains or loses what: for each role, the permissions gained and lost, and how many
    active accounts hold it."""
    active = [s for s in staff if s.get("active")]
    out = []
    for rid in list(old.roles) + [r for r in new.roles if r not in old.roles]:
        before, after = old.permissions([rid]), new.permissions([rid])
        if before == after and (rid in old.roles) == (rid in new.roles):
            continue
        out.append(
            {
                "who": (new.roles.get(rid) or old.roles[rid]).title,
                "role": rid,
                "status": "added" if rid not in old.roles else "removed" if rid not in new.roles else "changed",
                "gains": sorted(after - before),
                "loses": sorted(before - after),
                "accounts": sum(1 for s in active if rid in role_list(s["role"])),
            }
        )
    return out


def dump(p: Policy) -> str:
    return json.dumps(p.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)


def of(user: dict) -> frozenset[str]:
    """Everything this staff member may do: what all their roles give."""
    return policy().permissions(roles_of(user))


def has(user: dict, permission: str) -> bool:
    if permission not in PERMISSIONS:
        raise KeyError(f"no such permission: {permission}")  # a typo in the code, not a refusal
    return permission in of(user)
