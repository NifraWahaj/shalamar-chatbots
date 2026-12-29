"""A family who asked Shalamar to stop taking part, withdrawn by staff (src/shalamar/staff_actions.py):
the Paediatrics chatbot cancels their check-ins and medicine reminders still waiting, sends none
from then on, and leaves them out of the study export. Their earlier conversations are kept.

    uv run pytest bots/paediatrics/tests/features/test_withdrawn.py
"""

from helpers import CH, case_data, e, in_the_study, paediatric_case, run_to_outcome

from shalamar import staff_actions
from shalamar_paediatrics.bot import PaediatricBot
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

PNEUMONIA = {"cough_or_difficult_breathing": True, "cough_duration_days": 3, "chest_indrawing": True}


def _family(tmp_path):
    store = SQLiteStore(tmp_path / "w.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", PNEUMONIA)
    in_the_study(store, "a")
    aid = store.get_conversation(CH, "a")["assessment_id"]
    return store, conv, aid


def test_withdrawn_check_ins_are_cancelled_and_the_export_leaves_them_out(check, tmp_path):
    store, conv, aid = _family(tmp_path)
    check("a check-in is waiting", [c["status"] for c in store.checkins_for(aid)], ["scheduled"])
    check("in the study export", len(case_data(store)), 1)
    case, reach, _described = paediatric_case(store, aid)
    bot = PaediatricBot(conv, CH)
    out = staff_actions.withdraw(store, case, reach, by="Dr A", withdrawn=bot.withdrawn)
    check("withdrawn", out, {"ok": True})
    check("its check-in cancelled", [(c["status"], c["note"]) for c in store.checkins_for(aid)],
          [("cancelled", "withdrawn from the study")])  # fmt: skip
    check("left out of the study export", case_data(store), [])
    # They write again, are asked again, and say no: still out of it (they were back in the file before).
    number = store.first_contact(aid)[1]
    store.set_consent(number, "paediatrics", "declined")
    check("and after a later no", case_data(store), [])
    check("and their study answer is cleared, to be asked again", store.study(number, "paediatrics"), None)
    store.set_consent(number, "paediatrics", "agreed")
    store.set_study(number, "paediatrics", True)
    check("back once they agree", len(case_data(store)), 1)
    check("what they said is kept", len(store.messages(aid)) > 0, True)
