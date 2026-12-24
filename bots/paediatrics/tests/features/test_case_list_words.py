"""What the paediatric chatbot gives the shared case list of a check (src/shalamar/cases.py,
`cases`): values only (the child's age, how many answers, why a person should look now by its
declared reason); the platform writes the words, which are the ones the list always showed.

    uv run pytest bots/paediatrics/tests/features/test_case_list_words.py
"""

from datetime import UTC, datetime, timedelta

from helpers import CH, e, run_to_outcome

from shalamar import cases
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.description import DESCRIPTION
from shalamar_paediatrics.staff import cases as staff_cases
from shalamar_paediatrics.store import SQLiteStore

EMERGENCY = {"unable_to_drink": True}


def test_a_check_in_that_needs_a_person(check):
    trouble = staff_cases.checkin_trouble
    check("staff to phone", trouble({"status": "staff_call"}), "checkin_call")
    check("not answered", trouble({"status": "unanswered"}), "checkin_unanswered")
    check("not improving", trouble({"status": "answered", "outcome": "yellow"}), "checkin_worse")
    check("better", trouble({"status": "answered", "outcome": "green"}), None)
    check("none", trouble(None), None)
    words = DESCRIPTION.attention_reasons
    check("each in the words the list always used", [words[k] for k in ("checkin_call", "checkin_unanswered",
          "checkin_worse")], ["Check-in: phone the family", "Check-in not answered", "Check-in: not improving"])  # fmt: skip


def test_a_family_who_cannot_get_to_the_emergency(check, tmp_path):
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", EMERGENCY)
    conv.handle(CH, "a", "I can't get there")
    (row,) = staff_cases.case_list(store, engine=e)
    check("how far it got: a count", isinstance(row["steps"], int), True)
    check("flagged for a person, by its reason", row["attention"], "cannot_go")
    check("in the words the list always used", DESCRIPTION.attention_reasons["cannot_go"],
          "Emergency: family can't get there, phone them")  # fmt: skip
    later = datetime.now(UTC) + timedelta(hours=25)
    check("for a day", staff_cases.case_list(store, engine=e, now=later)[0]["attention"], None)
    check("the list takes it", cases.row_problem(row, DESCRIPTION), None)
