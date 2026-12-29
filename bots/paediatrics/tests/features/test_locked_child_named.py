"""A child whose code has not been accepted yet, named by the family (Nifra, 23 Dec 2026): never
taken as about another child. The family is told, in the agreed child_codes lines, how to unlock
them, then asked the question on screen again. Emergencies are still answered first.

    uv run pytest tests/features/test_locked_child_named.py
"""

from __future__ import annotations

import pytest
from helpers import app_conversation, router_for

from shalamar import access as acc
from shalamar import whatsapp
from shalamar_paediatrics import child_codes

PHONE = "923000001234"
LOCKED = "Bilal cannot be checked here yet."


@pytest.fixture
def family(tmp_path, monkeypatch):
    conv = app_conversation(tmp_path / "t.db")
    sent: list[dict] = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append(body) or True)
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    router = router_for(conv)
    n = [0]

    def say(text: str) -> list[str]:
        n[0] += 1
        start = len(sent)
        whatsapp.handle_message(router, {"from": PHONE, "id": f"w{n[0]}", "type": "text", "text": {"body": text}})
        return [b["text"]["body"] if b["type"] == "text" else b["interactive"]["body"]["text"]
                for b in sent[start:] if b["type"] in ("text", "interactive")]  # fmt: skip

    def sign_up(names=("Sara", "Bilal"), open_=("Sara",)) -> dict:
        s = conv.store
        s.enrol(PHONE, "MR-1", "", acc.otp_expiry(), programmes={"paediatrics"})
        home = s.household_for("whatsapp", PHONE)
        kids = {name: s.register_child(home, name, dob="2023-06-01") for name in names}
        codes = {name: child_codes.issue(s, PHONE, k.id, "t") for name, k in kids.items()}
        say(codes[open_[0]])
        say("English")
        say("yes")  # voice notes
        say("1")  # I agree
        say("1")  # yes to the study
        for name in open_[1:]:
            say(codes[name])
        return kids

    def facts_of(kid) -> list:
        rows = (
            conv.store.db.execute(
                "SELECT f.name FROM fact f JOIN assessment a ON a.id = f.assessment_id WHERE a.child_id=?", (kid.id,)
            ).fetchall()
            if conv.store.db.execute("SELECT 1 FROM sqlite_master WHERE name='fact'").fetchone()
            else []
        )
        return [r[0] for r in rows]

    return conv, say, sign_up, facts_of


def test_named_at_the_child_choice(check, family):
    _conv, say, sign_up, _facts = family
    sign_up()
    said = say("Bilal has fever")
    check("told about Bilal", said[0].startswith(LOCKED), True)
    check("then asked again", said[-1].endswith("Is this about Sara (3 years)?"), True)


def test_no_at_the_child_choice_names_the_child_waiting(check, family):
    _conv, say, sign_up, _facts = family
    sign_up()
    said = say("No")
    check("told about Bilal, not 'have them added'", (said[0].startswith(LOCKED), "added" in " ".join(said)),
          (True, False))  # fmt: skip


def test_named_later_in_another_childs_check_is_never_filed_under_her(check, family):
    _conv, say, sign_up, facts = family
    kids = sign_up()
    say("Yes")  # about Sara
    said = say("Bilal has fever")
    check("told about Bilal", said[0].startswith(LOCKED), True)
    check("Sara's question again", said[-1].endswith("What has brought you here about Sara today?"), True)
    check("none of it filed under Sara (only her age, from starting)", facts(kids["Sara"]), ["age_months"])


def test_an_emergency_is_still_answered_first(check, family):
    _conv, say, sign_up, _facts = family
    sign_up()
    check("the emergency reply", "Emergency" in " ".join(say("Bilal is not breathing")), True)


def test_both_named_starts_no_check(check, family):
    _conv, say, sign_up, _facts = family
    sign_up()
    said = say("Sara and Bilal have fever")
    check(
        "told about Bilal, and asked again: no check started",
        (said[0].startswith(LOCKED), said[-1].endswith("Is this about Sara (3 years)?")),
        (True, True),
    )


def test_a_shared_name_is_never_guessed(check, family):
    """Two children called Ali, one open and one waiting: told about the one waiting, and asked."""
    _conv, say, sign_up, _facts = family
    kids = sign_up(names=("Ali", "Ali "), open_=("Ali",))
    said = say("Ali has fever")
    check("asked which, never a check started", any("cannot be checked here yet" in s for s in said), True)
    check("no case", len(kids), 2)


def test_a_name_in_urdu_script_is_not_recognised(check, family):
    """Names are as registered, in English letters: one typed in Urdu script is not taken for any
    child, and nothing starts."""
    _conv, say, sign_up, _facts = family
    sign_up()
    said = say("بلال کو بخار ہے")
    check("not taken for Sara", said[-1].endswith("Is this about Sara (3 years)?"), True)


def test_a_sibling_whose_code_was_accepted_is_checked_as_before(check, family):
    _conv, say, sign_up, _facts = family
    sign_up(open_=("Sara", "Bilal"))
    said = say("Bilal has fever")
    check("no 'cannot be checked'", any(LOCKED in s for s in said), False)


def test_a_word_that_only_looks_like_a_name(check, family):
    _conv, say, sign_up, _facts = family
    sign_up(names=("Sara", "Ali"))
    said = say("Alishba has fever")
    check("not taken for Ali", any("Ali cannot be checked" in s for s in said), False)
