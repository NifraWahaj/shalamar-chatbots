"""An emergency from a family whose code staff replaced (Nifra, 23 Dec 2026: "Yes, emergencies
only"): while the new code waits, an emergency they type gets the chatbot's emergency reply and its
staff the alert; everything else still gets "Please send your Shalamar code". A number that never
had the programme open gets only the code reply, emergencies included.

Through the real WhatsApp path, the platform asking the Paediatrics chatbot (its `emergency` hook).

    uv run pytest tests/features/test_emergency_while_code_waits.py
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from helpers import app_conversation, router_for

from shalamar import access as acc
from shalamar import numbers, whatsapp
from shalamar_paediatrics import child_codes

PHONE = "923000007001"
URGENT = "she is not breathing"


@pytest.fixture
def family(tmp_path, monkeypatch):
    conv = app_conversation(tmp_path / "t.db")
    sent: list[dict] = []
    monkeypatch.setattr(whatsapp, "send", lambda to, body, store=None: sent.append(body) or True)
    monkeypatch.setattr(whatsapp, "show_typing", lambda wamid: None)
    router = router_for(conv)
    n = [0]

    def say(text: str, phone: str = PHONE) -> list[str]:
        n[0] += 1
        start = len(sent)
        whatsapp.handle_message(router, {"from": phone, "id": f"w{n[0]}", "type": "text", "text": {"body": text}})
        out = []
        for b in sent[start:]:
            if b["type"] == "text":
                out.append(b["text"]["body"])
            elif b["type"] == "interactive":
                out.append(b["interactive"]["body"]["text"])
        return out

    def sign_up(names=("Ayesha",), language="English", phone: str = PHONE) -> list:
        store = conv.store
        store.enrol(phone, "MR-1", "", acc.otp_expiry(), programmes={"paediatrics"})
        home = store.household_for("whatsapp", phone)
        kids = [store.register_child(home, name, dob="2024-01-01") for name in names]
        say(child_codes.issue(store, phone, kids[0].id, "test"), phone)
        say(language, phone)
        say("1", phone)  # I agree
        return kids

    def reissue(kid, phone: str = PHONE) -> None:
        child_codes.issue(conv.store, phone, kid.id, "test")

    def alerts() -> list[str]:
        return [a["kind"] for a in conv.store.platform.alerts()]

    return conv, router, say, sign_up, reissue, alerts


def _emergency(words: list[str]) -> bool:
    joined = " ".join(words)
    return "Emergency" in joined or "ایمرجنسی" in joined


def test_only_child_reissued_emergency_answered_anything_else_asked_for_the_code(check, family):
    _conv, _router, say, sign_up, reissue, alerts = family
    (ayesha,) = sign_up()
    reissue(ayesha)
    before = alerts().count("emergency")
    check("an emergency: the emergency reply", _emergency(say(URGENT)), True)
    check("and staff alerted", alerts().count("emergency"), before + 1)
    check("anything else: the code reply", say("she has a cough")[-1], acc.SEND_CODE)


def test_in_urdu_too(check, family):
    _conv, _router, say, sign_up, reissue, _alerts = family
    (ayesha,) = sign_up(language="Urdu")
    reissue(ayesha)
    check("the emergency reply, in Urdu", "ایمرجنسی" in " ".join(say("سانس نہیں لے رہی")), True)


def test_second_child_still_open_the_chatbot_answers_as_before(check, family):
    conv, _router, say, sign_up, reissue, _alerts = family
    ayesha, ali = sign_up(names=("Ayesha", "Ali"))
    say(child_codes.issue(conv.store, PHONE, ali.id, "test"))  # Ali's code sent too
    reissue(ayesha)
    check("still open through Ali", conv.store.platform.programme_unlocked(PHONE, "paediatrics"), True)
    check("an emergency is answered, by the chatbot as before", _emergency(say(URGENT)), True)


def test_never_accepted_gets_only_the_code_reply(check, family):
    conv, _router, say, _sign_up, _reissue, alerts = family
    conv.store.enrol(PHONE, "MR-1", "", acc.otp_expiry(), programmes={"paediatrics"})
    home = conv.store.household_for("whatsapp", PHONE)
    kid = conv.store.register_child(home, "Ayesha", dob="2024-01-01")
    child_codes.issue(conv.store, PHONE, kid.id, "test")
    said = say(URGENT)
    check("no emergency reply", _emergency(said), False)
    check("no emergency alert", "emergency" in alerts(), False)


def test_a_removed_family_starts_again_from_nothing(check, family):
    conv, _router, say, sign_up, _reissue, _alerts = family
    sign_up()
    numbers.remove_family(conv.store.platform, {"username": "admin", "name": "Admin"}, PHONE)
    check("the record that a code was accepted goes too", conv.store.platform.code_once_accepted(PHONE, "paediatrics"),
          False)  # fmt: skip
    check("an emergency now gets the not-registered reply", _emergency(say(URGENT)), False)


def test_a_failing_or_slow_check_gives_the_code_reply_and_an_alert(check, family, monkeypatch):
    _conv, router, say, sign_up, reissue, alerts = family
    (ayesha,) = sign_up()
    reissue(ayesha)
    bot = router.bots["paediatrics"]

    def broken(*args):
        raise RuntimeError("its store is locked")

    monkeypatch.setattr(bot, "emergency", broken)
    check("failing: the code reply", say(URGENT)[-1], acc.SEND_CODE)
    check("staff told to phone the family", "error" in alerts(), True)

    def slow(*args):
        time.sleep(router.described["paediatrics"].time_limit + 0.5)

    monkeypatch.setattr(bot, "emergency", slow)
    check("too slow: the code reply", say(URGENT)[-1], acc.SEND_CODE)


HELD = ("paused", "stopped", "doctor", "declined", "withdrawn")


def _hold(conv, how: str) -> None:
    store = conv.store.platform
    if how == "paused":
        store.pause(by="test", reason="maintenance")
    elif how == "stopped":
        store.hold(store.family_of("whatsapp", PHONE), "paediatrics", by="test")
    elif how == "doctor":
        store.set_doctor("whatsapp", PHONE, "dr", (datetime.now(UTC) + timedelta(hours=1)).isoformat())
    else:
        store.set_consent(PHONE, "paediatrics", how)


@pytest.mark.parametrize("how", HELD)
def test_whatever_staff_have_done_an_emergency_is_answered(check, family, how):
    """ "Emergencies only", with no exceptions (Nifra, 23 Dec 2026): paused, stopped, with a doctor or
    without the consent too. Everything else still gets the code reply, never a notice."""
    conv, _router, say, sign_up, reissue, alerts = family
    (ayesha,) = sign_up()
    reissue(ayesha)
    _hold(conv, how)
    before = alerts()
    check("anything else: only the code reply", say("she has a cough"), [acc.SEND_CODE])
    check("and no alert", alerts(), before)
    check("an emergency: the emergency reply", _emergency(say(URGENT)), True)
    check("and staff alerted", alerts().count("emergency"), before.count("emergency") + 1)
    kept = [r[0] for r in conv.store.platform.db.execute("SELECT text FROM message WHERE direction='in'")]
    check("their words kept only with the consent", URGENT in kept, how not in ("declined", "withdrawn"))
    told = conv.store.platform.db.execute("SELECT COUNT(*) FROM unavailable_notice").fetchone()[0]
    check("never told it is not available, so never told it is again", told, 0)
