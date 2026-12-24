"""
Who can do what: roles by job function, more than one per person; job titles give nothing.

    uv run pytest tests/features/test_permissions.py
"""

import textwrap

import pytest

from shalamar import api_models, permissions
from shalamar.permissions import PolicyError


def _policy(tmp_path, text: str) -> permissions.Policy:
    path = tmp_path / "access.yaml"
    path.write_text(textwrap.dedent(text))
    return permissions.load(path)


MINIMAL = """
    roles:
      doctor: {title: Doctor, description: Treats., grants: [view_cases, act_on_cases]}
      front_desk: {title: Front desk, description: Registers., grants: [use_registry]}
    departments: {paediatrics: Paediatrics}
    job_titles:
      - {id: consultant, title: Consultant, short: C, department: paediatrics, rank: 1, roles: [doctor]}
"""


def test_the_shipped_set(check):
    pol = permissions.load()
    check(
        "every permission is in the contract", set(api_models.Capabilities.model_fields), set(permissions.PERMISSIONS)
    )
    given = {g for r in pol.roles.values() for g in r.grants}
    check("every permission is given to some role", set(permissions.PERMISSIONS) - given, set())
    check(
        "the five roles",
        list(pol.roles),
        ["system_admin", "programme_lead", "doctor", "registration_officer", "viewer"],
    )

    def can(roles, p):
        return p in pol.permissions(roles)

    check(
        "a doctor reads and acts on cases, and adds medicine",
        [can(["doctor"], p) for p in ("view_cases", "act_on_cases", "prescribe_medicine")],
        [True, True, True],
    )
    lead, doctor = pol.permissions(["programme_lead"]), pol.permissions(["doctor"])
    check(
        "a programme lead does all a doctor does, and runs the programme",
        (doctor - lead, sorted(lead - doctor)),
        (
            set(),
            [
                "export_study",
                "pause_chatbot",
                "read_audit",
                "read_audit_patients",
                "send_announcements",
                "withdraw_family",
            ],
        ),
    )
    check(
        "only a programme lead sees patients' details in the Audit Log",
        [r for r in pol.roles if can([r], "read_audit_patients")],
        ["programme_lead"],
    )
    check("a doctor does not manage accounts", can(["doctor"], "manage_staff"), False)
    check(
        "a viewer reads cases and acts on nothing",
        (can(["viewer"], "view_cases"), can(["viewer"], "act_on_cases")),
        (True, False),
    )
    check("a viewer does not read the Audit Log", can(["viewer"], "read_audit"), False)
    check(
        "a registration officer has the registry alone (and Help)",
        sorted(pol.permissions(["registration_officer"])),
        ["correct_number", "use_registry", "view_training"],
    )
    check(
        "a system administrator sees no conversations (separation of duties)",
        can(["system_admin"], "view_cases"),
        False,
    )
    check(
        "only they delete a family's records, on the registry",
        [r for r in pol.roles if can([r], "remove_family") and can([r], "use_registry")],
        ["system_admin"],
    )
    check("nor downloads case data", can(["system_admin"], "export_study"), False)
    check(
        "only they work in every programme",
        [r for r in pol.roles if can([r], "all_programmes")],
        ["system_admin"],
    )
    check(
        "each permission is named in a few words",
        [p.name for p in permissions.PERMISSIONS.values() if len(p.name) > 24 or p.name.endswith(".")],
        [],
    )
    check(
        "and runs the accounts and the Audit Log",
        (can(["system_admin"], "manage_staff"), can(["system_admin"], "read_audit")),
        (True, True),
    )
    check(
        "two roles give both: a doctor who also administers",
        can(["doctor", "system_admin"], "view_cases") and can(["doctor", "system_admin"], "manage_staff"),
        True,
    )
    check("stored as 'doctor,system_admin'", permissions.role_list("doctor,system_admin"), ["doctor", "system_admin"])

    titles = {j.id: j for j in pol.job_titles}
    check(
        "Paediatrics by seniority: MS first",
        sorted((j.rank, j.id) for j in pol.job_titles if j.department == "paediatrics")[0][1],
        "ms",
    )
    check(
        "the MS starts as a Viewer, an HOD as a Programme Lead, a house officer as a Doctor",
        [titles[j].roles for j in ("ms", "hod", "house_officer")],
        [["viewer"], ["programme_lead"], ["doctor"]],
    )
    check(
        "a registration officer starts as one",
        titles["registration_officer"].roles,
        ["registration_officer"],
    )
    check("a job title on its own gives nothing", permissions.of({"role": "", "job_title": "consultant"}), frozenset())


@pytest.mark.parametrize(
    ("label", "change", "message"),
    [
        ("a permission that does not exist", ("act_on_cases]", "act_on_casess]"), "no such permission act_on_casess"),
        (
            "a job title in a department that does not exist",
            ("department: paediatrics,", "department: surgery,"),
            "no such department surgery",
        ),
        (
            "a job title starting with a role that does not exist",
            ("roles: [doctor]", "roles: [surgeon]"),
            "no such role surgeon",
        ),
        ("a rank of 0", ("rank: 1", "rank: 0"), "greater than or equal to 1"),
    ],
)
def test_a_mistake_in_the_file_is_refused(check, tmp_path, label, change, message):
    with pytest.raises(PolicyError) as err:
        _policy(tmp_path, MINIMAL.replace(*change))
    check(f"{label}: refused, saying so", message in str(err.value), True)


def test_a_duplicate_job_title_is_refused(check, tmp_path):
    twice = (
        MINIMAL
        + "      - {id: consultant, title: Again, short: A, department: paediatrics, rank: 2, roles: [doctor]}\n"
    )
    with pytest.raises(PolicyError) as err:
        _policy(tmp_path, twice)
    check("refused", "more than once" in str(err.value), True)


def test_a_new_role_needs_no_code(check, tmp_path):
    nurse = MINIMAL.replace(
        "    departments:", "      nurse: {title: Nurse, description: Nurses., grants: [view_cases]}\n    departments:"
    )
    pol = _policy(tmp_path, nurse)
    check(
        "a Nurse role from the file alone",
        (pol.roles["nurse"].title, sorted(pol.permissions(["nurse"]))),
        ("Nurse", ["view_cases"]),
    )


def test_a_saved_set_with_a_removed_permission_still_loads(check, tmp_path):
    """The FHIR export was removed (export_fhir): a set an administrator saved before then still
    loads, without it, rather than stopping the staff pages."""
    import json

    from shalamar_paediatrics.store import SQLiteStore

    store = SQLiteStore(tmp_path / "p.db")
    saved = permissions.load().model_dump()
    saved["roles"]["system_admin"]["grants"].append("export_fhir")
    store.save_access_policy(json.dumps(saved), by="ada")
    permissions.bind(store)
    try:
        grants = permissions.policy().roles["system_admin"].grants
    finally:
        permissions.unbind()
    check("loads, without the removed permission", ("export_fhir" in grants, "manage_staff" in grants), (False, True))
