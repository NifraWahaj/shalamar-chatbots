"""Who is looking after a case: a doctor takes it, and marks it reviewed.

uv run pytest tests/features/test_assign.py
"""

from helpers import paediatric_calls

from shalamar import accounts, assign, cases
from shalamar_paediatrics import admin
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

PW = "a-long-test-password"
BOSS = {"id": "x", "username": "boss", "name": "Boss"}


def test_assign(check, tmp_path):

    store = SQLiteStore(tmp_path / "assign.db")
    e = Engine()
    conv = Conversation(e, store, require_enrolment=False)
    store.register_child(store.household_for("phone", "923000005001"), "Sana", dob="2024-01-01")
    conv.greeting("whatsapp", "923000005001")
    conv.handle("whatsapp", "923000005001", "yes")
    conv.handle("whatsapp", "923000005001", "she has fever")
    aid = store.get_conversation("whatsapp", "923000005001")["assessment_id"]
    aid = cases.resolve(
        store, paediatric_calls(store), aid
    )  # the case, as the staff pages name it (src/shalamar/cases.py)

    def person(username, roles, job=""):
        return accounts.create(
            store,
            BOSS,
            username,
            username.replace(".", " ").title(),
            roles,
            PW,
            job_title=job,
            works_in=["paediatrics"],
        )["staff"]

    hina, ho = person("dr.hina", ["doctor"], "medical_officer"), person("dr.ho", ["doctor"], "house_officer")
    viewer, desk = person("dr.hod", ["viewer"], "hod"), person("front.desk", ["front_desk"], "registration_officer")
    it = person("it.officer", ["system_admin"], "it_officer")

    v = assign.view(store, hina, aid)
    check("a new case is not taken; a doctor can take it", (v["assignment"], v["can"]["take"]), (None, True))
    check(
        "viewers, the front desk and IT cannot take it",
        [assign.view(store, p, aid)["can"]["take"] for p in (viewer, desk, it)],
        [False, False, False],
    )
    check("and are refused if they try", "error" in assign.take(store, viewer, aid), True)

    out = assign.take(store, hina, aid)
    check(
        "she takes it", (out["assignment"]["assignee_name"], out["assignment"]["status"]), ("Dr Hina (MO)", "assigned")
    )
    check(
        "the case list shows who has it",
        admin.conversations(store, engine=e)[0]["assignment"]["assignee_name"],
        "Dr Hina (MO)",
    )
    check("another doctor can take it over", assign.view(store, ho, aid)["can"]["take"], True)
    check(
        "only the doctor who has it can mark it reviewed",
        (assign.view(store, hina, aid)["can"]["review"], assign.view(store, ho, aid)["can"]["review"]),
        (True, False),
    )
    out = assign.review(store, hina, aid, "seen in OPD")
    check(
        "she marks it reviewed",
        (out["assignment"]["status"], out["assignment"]["reviewed_by"], out["assignment"]["note"]),
        ("reviewed", "Dr Hina (MO)", "seen in OPD"),
    )
    check("a reviewed case cannot be reviewed again", "error" in assign.review(store, hina, aid), True)
    acts = [
        row[0]
        for row in store.db.execute(
            "SELECT action FROM audit WHERE action LIKE 'case_%' AND action != 'case_viewed' ORDER BY id"
        )
    ]
    check("every step is in the Audit Log", acts, ["case_taken", "case_reviewed"])
    check(
        "an unknown case is not found (the staff pages answer 404)",
        cases.resolve(store, paediatric_calls(store), "nope"),
        None,
    )
