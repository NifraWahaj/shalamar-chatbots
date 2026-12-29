"""The "Who is this about?" question within WhatsApp's limits (Meta's documentation): a button
holds 20 characters, a list row 24, the line under a row 72. A child's name and age that do not
fit a button make the question a list; a row they do not fit either is the name, with the age
under it; a name over 24 characters is cut to 23 and "…". Before, "Muhammad
Abdullah (11 months)" went out cut to a 24-character button, which WhatsApp refuses.

    uv run pytest tests/features/test_child_buttons.py
"""

import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from helpers import router_for

from shalamar import access as acc
from shalamar import clock, whatsapp
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.store import SQLiteStore

PHONE = "923000009301"
got: list = []


@pytest.fixture(autouse=True)
def phone_line(monkeypatch):
    got.clear()
    monkeypatch.setattr(
        whatsapp,
        "send",
        lambda to, body, store=None: (
            got.append(whatsapp.translation.message(body, store.family_language(to) if store else None)) or True
        ),
    )
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: None)  # as recorded: no pictures or voice notes
    monkeypatch.setattr(whatsapp, "ROUTER", None)


def asked(kids, language="en"):
    """What a signed-up family with these children (name, age in months) is asked first."""
    store = SQLiteStore(Path(tempfile.mkdtemp()) / "t.db")
    conv = Conversation(Engine(), store, require_enrolment=True)
    store.enrol(PHONE, "MR-1", "", acc.otp_expiry(), by="test", programmes={"paediatrics"})
    store.grant_access(PHONE)
    store.set_consent(PHONE, "paediatrics", "agreed")
    store.set_study(PHONE, "paediatrics", True)
    store.set_family_language(PHONE, language)
    store.set_programmes(PHONE, {"paediatrics"})
    home = store.household_for("phone", PHONE)
    for n, (name, months) in enumerate(kids):
        born = clock.today() - timedelta(days=round(months * 30.4375))
        kid = store.register_child(home, name, dob=born.isoformat(), emr_id=f"MR-K{n}")
        store.set_child_code(kid.id, "", "", by="test", phone=PHONE)
        store.accept_child_code(kid.id)
    whatsapp.handle_message(router_for(conv), {"from": PHONE, "id": "w1", "type": "text", "text": {"body": "hello"}})
    question = [b for b in got if b["type"] == "interactive"][-1]["interactive"]
    return conv, question


def rows(question):
    action = question["action"]
    if question["type"] == "button":
        return [b["reply"]["title"] for b in action["buttons"]]
    return [(r["title"], r.get("description")) for s in action["sections"] for r in s["rows"]]


def within_limits(question):
    action = question["action"]
    if question["type"] == "button":
        return all(len(b["reply"]["title"]) <= 20 for b in action["buttons"]) and len(action["buttons"]) <= 3
    found = [r for s in action["sections"] for r in s["rows"]]
    return (
        len(found) <= 10
        and len(action["button"]) <= 20
        and all(len(r["title"]) <= 24 and len(r.get("description", "")) <= 72 for r in found)
    )


def test_short_names_keep_their_buttons(check):
    _, question = asked([("Sara", 30), ("Ali", 8)])
    check("buttons, as before", question["type"], "button")
    check("name and age on each", rows(question), ["Sara (2 years)", "Ali (8 months)"])


def test_a_long_name_and_age_make_a_list(check):
    _, question = asked([("Muhammad Abdullah", 11), ("Fatima Zahra", 23)])
    check("a list", question["type"], "list")
    check("the same question", question["body"]["text"].endswith("\n\nWho is this about?"), True)
    check("the list's button", question["action"]["button"], "Choose")
    check(
        "the age under a name only where both do not fit a row",
        rows(question),
        [("Muhammad Abdullah", "11 months"), ("Fatima Zahra (23 months)", None)],
    )
    check("within WhatsApp's limits", within_limits(question), True)


def test_three_children_one_long(check):
    _, question = asked([("Muhammad Ibrahim Khan", 40), ("Ayesha Siddiqa", 30), ("Ali", 8)])
    check(
        "only the long one split",
        rows(question),
        [("Muhammad Ibrahim Khan", "3 years"), ("Ayesha Siddiqa (2 years)", None), ("Ali (8 months)", None)],
    )
    check("within WhatsApp's limits", within_limits(question), True)


def test_a_name_over_a_row_is_cut(check):
    _, question = asked([("Muhammad Abdul Rehman Khan", 50), ("Zainab", 0.7)])
    check("cut to 23 and an ellipsis, the age under it", rows(question)[0], ("Muhammad Abdul Rehman K…", "4 years"))
    check("the other as it was", rows(question)[1], ("Zainab (3 weeks)", None))
    check("within WhatsApp's limits", within_limits(question), True)


def test_in_urdu(check):
    _, question = asked([("Muhammad Abdullah", 11), ("Fatima Zahra", 23)], "ur")
    check("a list", question["type"], "list")
    check("the question in Urdu", question["body"]["text"].endswith("یہ کس کے بارے میں ہے؟"), True)
    check("the button in Urdu", question["action"]["button"], "منتخب کریں")
    titles = rows(question)
    check("the age under the name in Urdu", titles[0], ("Muhammad Abdullah", "11 مہینے"))
    check("a row that fits keeps its age in Urdu", titles[1][0].lstrip("\u200f"), "Fatima Zahra (23 مہینے)")
    check("within WhatsApp's limits, marks counted", within_limits(question), True)


def test_urdu_short_names_keep_their_buttons(check):
    _, question = asked([("Sara", 30), ("Ali", 8)], "ur")
    check("buttons", question["type"], "button")
    check("within WhatsApp's limits", within_limits(question), True)


def test_a_tap_on_a_row_picks_that_child(check):
    conv, question = asked([("Muhammad Abdullah", 11), ("Fatima Zahra", 23)])
    first = question["action"]["sections"][0]["rows"][0]["id"]
    got.clear()
    whatsapp.handle_message(
        router_for(conv),
        {
            "from": PHONE,
            "id": "w2",
            "type": "interactive",
            "interactive": {"type": "list_reply", "list_reply": {"id": first, "title": "Muhammad Abdullah"}},
        },
    )
    said = " ".join(
        b.get("text", {}).get("body", "") or b.get("interactive", {}).get("body", {}).get("text", "") for b in got
    )
    check("asked about Muhammad Abdullah", "Muhammad Abdullah" in said, True)
    check("not about Fatima Zahra", "Fatima Zahra" in said, False)


def test_typing_the_name_still_works(check):
    conv, _ = asked([("Muhammad Abdullah", 11), ("Fatima Zahra", 23)])
    got.clear()
    whatsapp.handle_message(router_for(conv), {"from": PHONE, "id": "w3", "type": "text", "text": {"body": "Fatima"}})
    said = " ".join(
        b.get("text", {}).get("body", "") or b.get("interactive", {}).get("body", {}).get("text", "") for b in got
    )
    check("asked about Fatima Zahra", "Fatima Zahra" in said, True)
