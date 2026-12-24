"""The admin view's flowchart and conversation paths.

uv run pytest tests/features/test_admin.py
"""

from collections import Counter

from helpers import CH, begin_check, e, listed, run_to_outcome

from shalamar import chart, staff_actions
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.description import DESCRIPTION
from shalamar_paediatrics.staff import cases as staff_cases
from shalamar_paediatrics.store import SQLiteStore


def test_admin(check, tmp_path):

    g = chart.of(DESCRIPTION)
    ids = [n["id"] for n in g["nodes"]]
    check("every node appears once", [k for k, v in Counter(ids).items() if v > 1], [])
    check(
        "every edge joins two real nodes",
        [x["id"] for x in g["edges"] if x["source"] not in ids or x["target"] not in ids],
        [],
    )
    # A reading for the doctor only (the temperature) decides nothing, so it is not on the chart.
    record_only = {n for n, s in e.signs.items() if s.get("record_only") or s.get("asked") is False}
    check(
        "every question in the rulebook is on the chart",
        sorted(set(e.signs) - record_only - {i[2:] for i in ids if i.startswith("q:")}),
        [],
    )
    check(
        "every classification is on the chart",
        sorted(
            {c["name"] for m in e.modules for c in m["classifications"]} - {i[2:] for i in ids if i.startswith("c:")}
        ),
        [],
    )
    col = {n["id"]: n["x"] for n in g["nodes"]}
    check(
        "danger signs sit in the danger signs column",
        col["q:unable_to_drink"] == col["q:convulsions"] < col["q:cough_or_difficult_breathing"],
        True,
    )

    tmp = tmp_path / "admin.db"
    conv = Conversation(e, SQLiteStore(tmp), require_enrolment=False)
    run_to_outcome(conv, "a", {"cough_or_difficult_breathing": True, "cough_duration_days": 3, "chest_indrawing": True})
    cs = listed(conv.store)
    check("the conversation is listed", len(cs), 1)
    check("the channel is not shown", "Web" in cs[0]["who"] or "WhatsApp" in cs[0]["who"], False)
    p = staff_cases.case(e, conv.store, cs[0]["ref"])
    signs = [s["question"] for s in p["answered"]]
    check("path starts with age", signs[0], "age_months")
    check(
        "danger signs come before the cough questions",
        signs.index("unable_to_drink") < signs.index("chest_indrawing"),
        True,
    )
    check("outcome is seen today", p["outcome"], "seen_today")
    check("the finding is on the path", {"result": "PNEUMONIA", "certain": True} in p["found"], True)
    check(
        "a question asked the other way round shows the parent's answer",
        next(s["answer"] for s in p["answered"] if s["question"] == "unable_to_drink"),
        "Yes",
    )
    chat = [m | {"notes": [], **p["marks"].get(str(m["id"]), {})} for m in conv.store.messages(cs[0]["ref"])]
    check("the whole chat is kept, both sides", {m["direction"] for m in chat}, {"in", "out"})
    check("it starts with the greeting", chat[0]["direction"], "out")
    check(
        "the parent's first messages are there, as written",
        [m["text"] for m in chat if m["direction"] == "in"][:2],
        ["yes", "my child is unwell"],
    )
    answered = [n for m in chat for n in m["notes"] if n["kind"] == "answer"]
    check("each reply is marked with what it answered", len(answered) >= 5, True)
    check("the outcome is in the chat", [m["result"] for m in chat if "result" in m] == ["seen_today"], True)
    check("an unknown id is refused", staff_cases.case(e, conv.store, "nope"), None)
    check(
        "a phone number is shown by its last four digits only", staff_actions.who("whatsapp", "923001234567"), "•••4567"
    )

    # A message Meta did not accept shows under System status.
    from shalamar import health

    health.DB_PATH = tmp
    check("no failed messages: delivery is fine", health.check_delivery()[0], "ok")
    conv.store.link_phone("923001230101", conv.store.household_for("whatsapp", "923001230101"), "")
    conv.store.audit("send_failed", channel="whatsapp", sender_id="923001230101", detail="Meta error 401")
    state, detail = health.check_delivery()
    check(
        "a failed message shows as a problem, with the family's number (read from the family: the log keeps IDs)",
        (state, "...0101" in detail),
        ("fail", True),
    )
    conv.store.audit("send_failed", channel="whatsapp", sender_id="923009990000", detail="Meta error 401")
    check(
        "a number on no family's record, without a number",
        "number no longer on record" in health.check_delivery()[1],
        True,
    )
    # The "?" guideline help (Dr. Ahmed): every question says where it comes from.
    help_ = DESCRIPTION.questions
    check(
        "every question has at least one rule behind it",
        [k for k, v in help_.items() if not v.rules and k not in record_only],
        [],
    )
    pinch = help_["skin_pinch_slow"]
    check("the skin pinch points to the booklet's dehydration page", 6 in {r.page for r in pinch.rules}, True)
    # Shalamar's own questions outside the guideline ("Is anything else worrying you?") are
    # marked `supplementary` and have no booklet page.
    supplementary = {
        k
        for k in help_
        for m in e.modules
        for c in m["classifications"]
        if c.get("supplementary") and k in str(c["when"])
    }
    check(
        "every rule comes from the IMNCI booklet",
        [k for k, v in help_.items() if not any(r.page for r in v.rules) and k not in record_only | supplementary],
        [],
    )


def test_a_tapped_button_shows_its_words(check, tmp_path):
    """Found in a portal check: a tapped "Watch video" was logged as "show picture" (the id
    both the picture and the video buttons send)."""
    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    out = begin_check(conv, "923000000777", "my child has a cough")
    # Through the danger signs to the first question with a clip (the sleepy one).
    for answer in ("yes", "no", "no"):
        if any(r.data.get("offer") for r in out):
            break
        out = conv.handle(CH, "923000000777", answer)
    offer = next(r.data["offer"] for r in out if r.data.get("offer"))
    conv.handle(CH, "923000000777", "show picture")
    aid = store.get_conversation(CH, "923000000777")["assessment_id"]
    marks = staff_cases.case(e, store, aid)["marks"]
    taps = [marks[str(m["id"])].get("text", m["text"]) for m in store.messages(aid) if m["direction"] == "in"]
    check("the tap shows the button's words", offer["options"][0]["label"] in taps, True)
    check("not its id", "show picture" in taps, False)
