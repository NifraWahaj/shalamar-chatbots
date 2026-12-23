"""The platform's store and the paediatric chatbot's, in one database file (platform step 6d): each
touches only its own tables; the chatbot's reaches the platform's data through the platform's
methods; removing a family or correcting its number takes the chatbot's records with it, in the same
transaction.

uv run pytest tests/features/test_store_split.py
"""

from __future__ import annotations

import re
from pathlib import Path

from shalamar.store import PlatformStore
from shalamar_paediatrics.store import SQLiteStore

SRC = Path(__file__).resolve().parents[4] / "src" / "shalamar"
PAEDIATRIC_STORE = Path(__file__).resolve().parents[2] / "src" / "shalamar_paediatrics" / "store"
PAEDIATRIC_TABLES = {
    "assessment",
    "checkin",
    "child",
    "child_link",
    "child_mr",
    "conversation",
    "doctor_review",
    "fact",
    "family_session",
    "finding",
    "medicine_course",
    "medicine_prompt",
    "push_subscription",
}
# The children's modules (they move to bots/paediatrics in step 6f), and the composition points that
# still name it until then (the services and their store).
PAEDIATRIC_MODULES = {
    "admin",
    "ages",
    "answers",
    "checkins",
    "child_codes",
    "conversation",
    "decision_trace",
    "engine",
    "integration_api",
    "medicine",
    "movecase",
    "paediatric_api",
    "paediatric_audit",
    "paediatric_bot",
    "paediatric_description",
    "paediatric_items",
    "paediatric_models",
    "question_replies",
    "questions",
    "registration",
    "results",
    "speaker",
    "study",
    "study_export",
}
_TABLE = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+([a-z_]+)\b")


def _tables(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    found = set(_TABLE.findall(text))
    # Tables named in a list of tuples or strings the store loops over ("UPDATE {table} ...").
    for block in re.findall(r"for table in \(([^)]*)\)", text):
        found |= set(re.findall(r'"([a-z_]+)"', block))
    return found


def test_each_store_touches_only_its_own_tables(check):
    platform = set().union(*(_tables(p) for p in (SRC / "store").glob("*.py")))
    paediatric = set().union(*(_tables(p) for p in PAEDIATRIC_STORE.glob("*.py")))
    check("the platform's store, none of the chatbot's", sorted(platform & PAEDIATRIC_TABLES), [])
    check("the chatbot's store, only its own", sorted(paediatric - PAEDIATRIC_TABLES), [])


def test_no_platform_module_reads_a_childrens_table(check):
    touched = {
        p.stem: sorted(_tables(p) & PAEDIATRIC_TABLES) for p in SRC.glob("*.py") if p.stem not in PAEDIATRIC_MODULES
    }
    check("platform modules touch no children's table", {k: v for k, v in touched.items() if v}, {})


def _family(store):
    store.enrol("923000008801", "", "", "2099-01-01T00:00:00+00:00", by="test", programmes={"paediatrics"})
    home = store.household_for("phone", "923000008801")
    store.link_phone("923000008801", home, "Mother")
    kid = store.register_child(home, "Sara", dob="2024-01-01")
    aid = store.start_assessment(kid.id).id
    store.save_conversation("whatsapp", "923000008801", child_id=kid.id, assessment_id=aid, stage="asking")
    store.set_child_code(kid.id, "h", "2099-01-01T00:00:00+00:00", phone="923000008801")
    store.add_alert("quiet", "Quiet", subject=kid.id, programme="paediatrics")
    return home, kid, aid


def test_removing_a_family_takes_the_chatbots_records(check, tmp_path):
    store = SQLiteStore(tmp_path / "split.db")
    _home, kid, _aid = _family(store)
    gone = store.platform.forget_phone("923000008801")
    check("what went, as before, and the numbers (to tell the chatbots, review A9)", gone,
          {"children": 1, "assessments": 1, "messages": 0, "numbers": 1, "phones": ["923000008801"],
           "counted": [(1, "child", "children"), (1, "assessment", "")]})  # fmt: skip
    count = "SELECT COUNT(*) FROM {}"  # the three tables named below, not input
    left = {t: store.db.execute(count.format(t)).fetchone()[0] for t in ("child", "assessment", "conversation")}
    check("the chatbot's rows are gone", left, {"child": 0, "assessment": 0, "conversation": 0})
    check(
        "so are the platform's rows about them",
        (store.platform.code("paediatrics", kid.id), store.alerts()),
        (None, []),
    )


def test_correcting_a_number_moves_the_chatbots_records(check, tmp_path):
    store = SQLiteStore(tmp_path / "renumber.db")
    _family(store)
    check("moved", store.platform.change_phone("923000008801", "923000008802"), True)
    check(
        "its conversation goes with the number", store.get_conversation("whatsapp", "923000008802")["stage"], "asking"
    )
    check("nothing left on the old one", store.get_conversation("whatsapp", "923000008801"), None)


def test_the_platform_store_works_without_a_chatbots(check, tmp_path):
    store = PlatformStore(tmp_path / "alone.db")
    store.enrol("923000008803", "", "", "2099-01-01T00:00:00+00:00", by="test", programmes={"paediatrics"})
    check("a number is removed with no chatbot store joined in", store.forget_phone("923000008803")["numbers"], 1)
