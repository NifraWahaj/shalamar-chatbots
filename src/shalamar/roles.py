"""
Who someone is (job title, department, seniority) and which roles they hold.

Both are in config/access.yaml (src/shalamar/permissions.py reads and checks it). Roles give
what someone can do; a job title gives nothing, it says who they are and which roles a new
account starts with. This module answers what the pages show about them.
"""

from __future__ import annotations

from typing import Any

from shalamar import permissions


def _policy() -> permissions.Policy:
    return permissions.policy()


def valid_roles(roles: list[str]) -> bool:
    """At least one role, each one the file has."""
    return bool(roles) and all(r in _policy().roles for r in roles)


def valid_job_title(job_id: str) -> bool:
    return not job_id or _policy().job_title(job_id) is not None


def describe(job_id: str) -> dict:
    """What the pages show for a job title: its title, short form, department and rank."""
    pol = _policy()
    j = pol.job_title(job_id or "")
    if not j:
        return {"job_title": "", "job_title_name": "", "job_title_short": "", "department": "", "rank": 0}
    return {
        "job_title": j.id,
        "job_title_name": j.title,
        "job_title_short": j.short,
        "department": pol.departments.get(j.department, j.department),
        "rank": j.rank,
    }


def role_titles(roles: str | list[str]) -> list[str]:
    pol = _policy()
    return [pol.roles[r].title for r in permissions.role_list(roles) if r in pol.roles]


def catalogue() -> dict[str, Any]:
    """Everything Staff Accounts needs: the roles, the job titles and the roles each starts with."""
    pol = _policy()
    return {
        "roles": [{"id": rid, "title": r.title, "description": r.description} for rid, r in pol.roles.items()],
        "job_titles": [
            {**j.model_dump(), "department": pol.departments.get(j.department, j.department)}
            for j in sorted(pol.job_titles, key=lambda j: (j.department, j.rank))
        ],
    }


def overview(staff: list[dict]) -> dict[str, Any]:
    """Roles and permissions, Overview: each role with what it can do and who holds it."""
    pol = _policy()
    active = [s for s in staff if s.get("active", 1)]
    return {
        "roles": [
            {
                "id": rid,
                "title": r.title,
                "description": r.description,
                "can": [text for key, text in permissions.PERMISSIONS.items() if key in r.grants],
                "people": [
                    {"name": s["name"], "job_title": describe(s.get("job_title", ""))["job_title_name"]}
                    for s in active
                    if rid in permissions.role_list(s["role"])
                ],
            }
            for rid, r in pol.roles.items()
        ],
    }
