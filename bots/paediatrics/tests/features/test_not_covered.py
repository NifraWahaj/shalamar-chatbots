"""A child brought for something the guideline does not cover.

    uv run pytest tests/features/test_not_covered.py

IMNCI checks danger signs, cough, diarrhoea, fever and ear problems. A
child with a broken arm answers no to all of them, and was being told
"you can care for your child at home" - something the assessment never
established. Now the outcome says what was and was not checked.
"""

from helpers import e, run_to_outcome

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore


def test_not_covered(check, tmp_path):

    tmp = tmp_path / "not_covered.db"
    conv = Conversation(e, SQLiteStore(tmp), require_enrolment=False)

    out = run_to_outcome(conv, "injury", {})
    res = next(x for x in out if x.kind == "result").data
    # Home care's headline: "You can care..." or, with the child's name, "Home care: ..." (rulebook `result`).
    home = ("You can care", "Home care")
    check("nothing covered: not told home care", res["header"].startswith(home), False)
    check("nothing covered: says so", res.get("not_covered"), True)
    # Said once, in when to come back, not again in the action.
    check(
        "nothing covered: points to Shalamar",
        "Shalamar" in res["advice"]["heading"] + " ".join(res["follow_up"]["lines"]),
        True,
    )
    check("nothing covered: says it once", "Shalamar" in res["action"], False)

    out = run_to_outcome(conv, "cold", {"cough_or_difficult_breathing": True, "cough_duration_days": 2})
    res = next(x for x in out if x.kind == "result").data
    check("a cough or cold is still home care", res["header"].startswith(home), True)
    check("and not flagged as not covered", res.get("not_covered"), None)

    out = run_to_outcome(conv, "sick", {"unable_to_drink": True})
    res = next(x for x in out if x.kind == "result").data
    check("a danger sign is still an emergency", res["colour"], "pink")
