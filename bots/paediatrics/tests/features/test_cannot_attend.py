"""A family sent to emergency that writes that it cannot get there.

    uv run pytest tests/features/test_cannot_attend.py

No button is offered and no care advice is given (the earlier advice was general for the outcome,
for example "keep feeding" for a breathing problem). After an emergency result, the family's own
words get one line, call 1122, and staff are alerted to phone them. Never a fresh assessment.
"""

from helpers import CH, e, run_to_outcome

from shalamar_paediatrics import admin
from shalamar_paediatrics.answers import _cannot_attend
from shalamar_paediatrics.conversation import Conversation
from shalamar_paediatrics.store import SQLiteStore

PINK = {"unable_to_drink": True}
YELLOW = {"cough_or_difficult_breathing": True, "cough_duration_days": 3, "chest_indrawing": True}
LINE = e.rules["cannot_attend"]["pink"]
SAID = ["I can't get there", "we cannot come", "no transport", "nahi aa sakte", "nahi pohanch sakte", "نہیں آ سکتے"]


def _texts(replies) -> list[str]:
    out = []
    for r in replies:
        out.append(r.text or "")
        data = r.data if isinstance(r.data, dict) else {}
        out += [str(o.get("label", "")) for o in data.get("options", [])]
    return out


def _assessments(store) -> int:
    return store.db.execute("SELECT COUNT(*) FROM assessment").fetchone()[0]


def test_recognised_in_english_roman_and_urdu(check):
    for phrase in SAID:
        check(f"{phrase!r} is recognised", _cannot_attend(phrase), True)
    for phrase in ["ok", "thanks", "she has a cough", "can I give her water", "going now", "yes", "nahi"]:
        check(f"{phrase!r} is not", _cannot_attend(phrase), False)


def test_no_button_after_any_result(check, tmp_path):
    conv = Conversation(e, SQLiteStore(tmp_path / "t.db"), require_enrolment=False)
    for who, answers in (("pink", PINK), ("yellow", YELLOW)):
        offered = " ".join(_texts(run_to_outcome(conv, who, answers))).lower()
        check(f"{who}: no 'can't get there' button", "get there" in offered or "get to shalamar" in offered, False)


def test_after_an_emergency_one_line_and_staff_alerted(check, tmp_path):
    for i, phrase in enumerate(SAID):
        store = SQLiteStore(tmp_path / f"{i}.db")
        conv = Conversation(e, store, require_enrolment=False)
        run_to_outcome(conv, "a", PINK)
        before = _assessments(store)
        out = conv.handle(CH, "a", phrase)
        check(f"{phrase!r}: one line, call 1122", _texts(out), [LINE])
        check(f"{phrase!r}: staff alerted", [a["kind"] for a in store.alerts()].count("cannot_attend"), 1)
        check(
            f"{phrase!r}: no fresh check",
            (_assessments(store), store.get_conversation(CH, "a")["stage"]),
            (before, "done"),
        )
        flagged = [c for c in admin.conversations(store, engine=e) if c["cannot_go_at"]]
        check(f"{phrase!r}: first in the portal's Needs attention", len(flagged), 1)


def test_not_after_seen_today_or_home_care(check, tmp_path):
    for colour, answers in (("yellow", YELLOW), ("green", {})):
        store = SQLiteStore(tmp_path / f"{colour}.db")
        conv = Conversation(e, store, require_enrolment=False)
        run_to_outcome(conv, "a", answers)
        out = conv.handle(CH, "a", "I can't get there")
        check(f"{colour}: not the emergency line", LINE in _texts(out), False)
        check(f"{colour}: no alert", "cannot_attend" in [a["kind"] for a in store.alerts()], False)
        check(f"{colour}: not flagged", [c["cannot_go_at"] for c in admin.conversations(store, engine=e)], [None])
