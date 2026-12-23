"""What the family was told is what every staff page shows, stamped with the rulebook version.

    uv run pytest tests/features/test_portal_colour.py

An outcome is never changed afterwards. When a rule changes, an old conversation keeps the colour
the family was told (with the rulebook it was decided under), and a difference with today's
rules is listed for a doctor to review ("Would differ today"), never shown as a new colour.
"""

from helpers import CH, e, run_to_outcome

from shalamar_paediatrics import admin, study_export
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

PNEUMONIA = {"cough_or_difficult_breathing": True, "cough_duration_days": 3, "chest_indrawing": True}


def _listed(store, aid):
    return next(c for c in admin.conversations(store, engine=e) if c["id"] == aid)


def test_a_new_outcome_is_stamped_with_the_rulebook(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", PNEUMONIA)
    aid = store.get_conversation(CH, "a")["assessment_id"]
    check("the version looks like app+fingerprint", "+" in e.version and len(e.version.split("+")[1]) == 8, True)
    check("stamped on the outcome", _listed(store, aid)["rules_version"], e.version)
    check("and on the case page", admin.path(e, store, aid)["rules_version"], e.version)
    row = next(r for r in study_export.rows(store.db, list(e.signs)) if r["chatbot_result"] == "yellow")
    check("and in the study export", row["rules_version"], e.version)
    check("nothing differs under the same rules", _listed(store, aid)["differs_today"], None)


def test_a_rule_change_never_changes_what_was_told(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", PNEUMONIA)
    aid = store.get_conversation(CH, "a")["assessment_id"]
    # As if an older rulebook had said home care when the family was told.
    store.db.execute("UPDATE assessment SET colour='green', rules_version=NULL WHERE id=?", (aid,))
    store.db.commit()
    listed = _listed(store, aid)
    check("the list shows what the family was told", listed["colour"], "green")
    check("an outcome from before versions is marked so", listed["rules_version"], None)
    check("and flags what today's rules would say", listed["differs_today"], "yellow")
    path = admin.path(e, store, aid)
    check("the case page shows what the family was told", path["outcome"], "green")
    check("its headline too", path["story"]["headline"]["colour"], "green")
    stored = store.db.execute("SELECT colour FROM assessment WHERE id=?", (aid,)).fetchone()[0]
    check("nothing was changed", stored, "green")


def test_an_emergency_from_typed_words_is_not_flagged(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    conv.greeting(CH, "b")
    conv.handle(CH, "b", "my child has a cough")
    conv.handle(CH, "b", "Sara")
    conv.handle(CH, "b", "3 years")
    conv.handle(CH, "b", "she is not breathing")
    row = store.db.execute("SELECT id, colour, state FROM assessment ORDER BY started_at DESC LIMIT 1").fetchone()
    check("closed as an emergency", (row[1], row[2]), ("pink", "complete"))
    # The answers alone hold no danger sign, but the emergency came from the parent's own words.
    check("the list shows the emergency", _listed(store, row[0])["colour"], "pink")
    check("and does not call it a difference", _listed(store, row[0])["differs_today"], None)
