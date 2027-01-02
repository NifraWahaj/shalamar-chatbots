"""
The result message's warning signs and timing line (rulebook `result`).

    uv run pytest tests/features/test_result_layout.py

"Go to Shalamar Emergency at once if <name>:" leaves out a sign the child already has: a child
with a fever is not told to come if they "develop a fever", nor a child breathing fast if they
"have fast breathing". There is one timing line: the booklet's check-up day when it gives one,
otherwise the 72 hours.
"""

from helpers import born, e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore

CH = "whatsapp"


def run(conv, phone, first, yes=(), breaths="30"):
    """Play a check: 'yes' for the signs in `yes`, 'no' for the rest. Returns the result's data."""
    store = conv.store
    out = conv.handle(CH, phone, "hi")
    out += conv.handle(CH, phone, "Yes")  # is this about <child>?
    out += conv.handle(CH, phone, first)
    for _ in range(60):
        state = store.get_conversation(CH, phone) or {}
        if state.get("stage") == "immunisation":
            out += conv.handle(CH, phone, "yes")
            continue
        if state.get("stage") != "asking":
            break
        sign = state["pending"]
        spec = conv.engine.signs[sign]
        if spec["type"] == "number":
            reply = breaths if sign == "breaths_per_minute" else "no" if spec.get("unit") == "temperature" else "2"
        else:
            reply = "yes" if (sign in yes) == (spec.get("polarity", "yes") == "yes") else "no"
        out += conv.handle(CH, phone, reply)
    return next(r.data for r in out if r.kind == "result")


def _conv(tmp_path, phone):
    conv = Conversation(e, SQLiteStore(tmp_path / "r.db"), require_enrolment=False)
    conv.store.register_child(conv.store.household_for(CH, phone), "Bilal", dob=born(36))
    return conv


def test_seen_today_leaves_out_signs_the_child_has(check, tmp_path):
    phone = "923000006001"
    data = run(
        _conv(tmp_path, phone),
        phone,
        "he has a cough and fever",
        yes={"cough_or_difficult_breathing", "fever"},
        breaths="55",
    )
    signs = data["advice"]["signs"]
    check("seen today", data["colour"], "yellow")
    check("heading names the child", data["advice"]["heading"], "Go to Shalamar Emergency at once if Bilal:")
    check("has a fever: not told 'develops a fever'", "develops a fever" in signs, False)
    check("breathing fast: not told 'has fast breathing'", "has fast breathing" in signs, False)
    check(
        "the other signs stay",
        [s for s in ("becomes sicker", "has difficult breathing") if s in signs],
        ["becomes sicker", "has difficult breathing"],
    )
    lines = data["follow_up"]["lines"]
    check("one timing line", len(lines), 1)
    check("the booklet's check-up day", "after 3 days" in lines[0], True)
    check("no second timing (72 hours)", "72 hours" in lines[0], False)


def test_home_care_keeps_every_sign_and_the_72_hours(check, tmp_path):
    phone = "923000006002"
    data = run(_conv(tmp_path, phone), phone, "he has a cough", yes={"cough_or_difficult_breathing"})
    signs = data["advice"]["signs"]
    check("home care", data["colour"], "green")
    check("no fever yet: told to come if one develops", "develops a fever" in signs, True)
    check("not breathing fast: told to come if they do", "has fast breathing" in signs, True)
    lines = data["follow_up"]["lines"]
    check("one timing line", len(lines), 1)
    check("no check-up day: the 72 hours", "If Bilal is not better within 72 hours" in lines[0], True)
