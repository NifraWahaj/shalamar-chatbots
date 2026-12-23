"""
For the study with Shalamar: the parent's own words with each check, the chatbot's result, and
the doctor's own triage and findings on the case, so they can be compared.

    uv run pytest tests/features/test_study.py
"""

from helpers import CH, e, run_to_outcome

from shalamar_paediatrics import study
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

DOCTOR = {"username": "dr.a", "name": "Dr. A", "role": "doctor", "job_title": "medical_officer"}
NURSE = {"username": "n.b", "name": "Nurse B", "role": "viewer", "job_title": "hod"}


def test_study(check, tmp_path, monkeypatch):
    store = SQLiteStore(tmp_path / "study.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", {"cough_or_difficult_breathing": True})
    aid = store.get_conversation(CH, "a")["assessment_id"]

    # The parent's words: "my child is unwell" went before the child was named; then the
    # opening question was answered with "3 years" (nothing about health) and asked again.
    v = study.view(store, DOCTOR, aid)
    check("the parent's own words are kept, each message on its line", v["parent_words"], "my child is unwell")
    check("next to the chatbot's result", v["chatbot"] in ("green", "yellow", "pink"), True)
    check("no doctor's triage yet", v["doctor"], None)
    check(
        "the answer came from the parent's tap", store.sources(aid).get("cough_or_difficult_breathing"), "asked_parent"
    )
    check("a doctor may enter it", v["can_enter"], True)
    check("a nurse may not", study.view(store, NURSE, aid)["can_enter"], False)

    # The doctor's own triage and findings
    check(
        "a nurse is refused",
        study.save(store, NURSE, aid, "yellow", "chest clear"),
        {"error": "Only doctors can enter the doctor's triage and findings."},
    )
    check("a colour that is not the booklet's is refused", "error" in study.save(store, DOCTOR, aid, "red", ""), True)
    check("an empty entry is refused", "error" in study.save(store, DOCTOR, aid, None, "  "), True)
    out = study.save(store, DOCTOR, aid, "yellow", "Fast breathing 52/min, no chest indrawing.")
    check(
        "saved: the doctor's colour, findings and name",
        (out["doctor"]["colour"], out["doctor"]["findings"], out["doctor"]["by"]),
        ("yellow", "Fast breathing 52/min, no chest indrawing.", "Dr. A"),
    )
    study.save(store, DOCTOR, aid, "green", "On review: 44/min, settled.")
    check("a later save replaces it", study.view(store, DOCTOR, aid)["doctor"]["colour"], "green")
    check(
        "an outcome that is not one of the three is refused",
        "error" in study.save(store, DOCTOR, aid, "green", "", "discharged"),
        True,
    )
    out = study.save(store, DOCTOR, aid, "green", "On review: 44/min, settled.", "sent_home")
    check("the outcome at the hospital is kept", out["doctor"]["outcome"], "sent_home")
    from shalamar_paediatrics import study_export

    row = study_export.rows(store.db, [])[0]
    check("and goes into the de-identified case data", row["hospital_outcome"], "sent_home")
    check("with the channel the family used, not how they are identified", row["channel"], CH)
    audit = [
        r["detail"] for r in store.db.execute("SELECT detail FROM audit WHERE action='doctor_findings' ORDER BY at")
    ]
    check(
        "every save is in the Audit Log, with what changed",
        [d.split(" ", 1)[1] for d in audit],
        ["-->yellow by dr.a", "yellow->green by dr.a", "green->green by dr.a"],
    )

    # Two opening messages: both kept
    store.register_child(store.household_for(CH, "b"), "Zara", dob="2024-05-01")
    conv.greeting(CH, "b")
    conv.handle(CH, "b", "yes")
    conv.handle(CH, "b", "its raining")
    conv.handle(CH, "b", "she has loose motions")
    bid = store.get_conversation(CH, "b")["assessment_id"]
    check(
        "after 'I can only help with...', both messages are kept",
        store.parent_words(bid).splitlines()[-2:],
        ["its raining", "she has loose motions"],
    )
    check(
        "and the words never answer a question: diarrhoea is still asked",
        "diarrhoea" in store.sources(bid),
        False,
    )
