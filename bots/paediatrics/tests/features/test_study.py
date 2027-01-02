"""
For the study with Shalamar: the parent's own words with each check, the chatbot's result, and
the doctor's own triage and findings on the case, so they can be compared.

    uv run pytest tests/features/test_study.py
"""

from helpers import CH, PAEDIATRIC, born, e, in_the_study, paediatric_calls, paediatric_case, run_to_outcome

from shalamar import assess, study
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

DOCTOR = {"username": "dr.a", "name": "Dr. A", "role": "study_assessor", "job_title": "medical_officer"}
OTHER = {"username": "dr.c", "name": "Dr. C", "role": "study_assessor", "job_title": "medical_officer"}
NURSE = {"username": "n.b", "name": "Nurse B", "role": "viewer", "job_title": "hod"}


def _view(store, user, aid):
    calls = paediatric_calls(store)
    return study.view(store.platform, calls, PAEDIATRIC, user, paediatric_case(store, aid)[0])


def _save(store, user, aid, outcome, findings, hospital=None):
    """Entered blind, on the Clinician Assessment page; then shown on the case page."""
    calls, case = paediatric_calls(store), paediatric_case(store, aid)[0]
    out = assess.record(
        store.platform, calls, PAEDIATRIC, user, case, outcome=outcome, findings=findings, hospital=hospital
    )
    return out if "error" in out else study.view(store.platform, calls, PAEDIATRIC, user, case)


def test_study(check, tmp_path, monkeypatch):
    store = SQLiteStore(tmp_path / "study.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", {"cough_or_difficult_breathing": True})
    in_the_study(store, "a")
    aid = store.get_conversation(CH, "a")["assessment_id"]

    # The parent's words: "my child is unwell" went before the child was named; then the
    # opening question was answered with "3 years" (nothing about health) and asked again.
    v = _view(store, DOCTOR, aid)
    check("the parent's own words are kept, each message on its line", v["opening"], "my child is unwell")
    check("next to the chatbot's result", v["chatbot"]["id"] in ("emergency", "seen_today", "home_care"), True)
    check("no doctor's triage yet", v["doctor"], None)
    check(
        "the answer came from the parent's tap", store.sources(aid).get("cough_or_difficult_breathing"), "asked_parent"
    )

    # The doctor's own triage and findings, entered blind
    check("a nurse is refused", _save(store, NURSE, aid, "seen_today", "chest clear").get("refused"), True)
    check("a result that is not the chatbot's is refused", "error" in _save(store, DOCTOR, aid, "red", ""), True)
    check("an entry without a triage is refused", "error" in _save(store, DOCTOR, aid, None, "  "), True)
    out = _save(store, DOCTOR, aid, "seen_today", "Fast breathing 52/min, no chest indrawing.")
    check(
        "saved: the doctor's colour, findings and name",
        (out["doctor"]["outcome"]["label"], out["doctor"]["findings"], out["doctor"]["by"]),
        ("Seen today", "Fast breathing 52/min, no chest indrawing.", "Dr. A"),
    )
    check("another assessor can't change it", _save(store, OTHER, aid, "home_care", "").get("refused"), True)
    _save(store, DOCTOR, aid, "home_care", "On review: 44/min, settled.")
    check("the one who recorded it can", _view(store, DOCTOR, aid)["doctor"]["outcome"]["id"], "home_care")
    check(
        "an outcome that is not one of the three is refused",
        "error" in _save(store, DOCTOR, aid, "home_care", "", "discharged"),
        True,
    )
    out = _save(store, DOCTOR, aid, "home_care", "On review: 44/min, settled.", "sent_home")
    check("the outcome at the hospital is kept", out["doctor"]["hospital"]["label"], "Treated and sent home")
    check("and stays on the server", store.platform.doctor_finding("paediatrics", aid)["hospital"], "sent_home")
    audit = [
        r["detail"] for r in store.db.execute("SELECT detail FROM audit WHERE action='doctor_findings' ORDER BY at")
    ]
    check(
        "every save is in the Audit Log, with what changed",
        [d.split(" ", 1)[1] for d in audit],
        ["paediatrics Seen today", "paediatrics Home care (was Seen today)", "paediatrics Home care"],
    )

    # Two opening messages: both kept
    store.register_child(store.household_for(CH, "b"), "Zara", dob=born(32))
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
