"""
A button tapped on a question the family has already answered.

    uv run pytest tests/features/test_stale_taps.py

WhatsApp leaves every button tappable for ever. A parent can tap Yes on "Is this about
jane (6 months)?", let the check move on, scroll up and tap No on the same old message: that
must not be taken. Worse, a choice's buttons sent their position
rather than their name, so an old "Yes" could arrive as the first option of a completely
different question and change the result with nothing to show it had happened.

Every button now carries the state it was sent for (conversation.state_token), and a tap whose
token no longer matches is answered with a line rather than taken as an answer.
"""

from helpers import Chat, as_messages, born, e

from shalamar import items, whatsapp
from shalamar.replies import Reply
from shalamar.router import tap_of
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.questions import state_token
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

MOTHER = "923000009301"
STAFF = {"name": "Nurse Test", "username": "nurse"}
YES_NO = [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}]


def signed_in(store, phone):
    registration.register(store, STAFF, phone, "", [{"name": "Ali", "dob": born(48)}])
    store.grant_access(phone)
    store.set_consent(phone, "paediatrics", "agreed")
    store.set_study(phone, "paediatrics", True)
    for kid in store.children(store.household_for("phone", phone)):
        store.accept_child_code(kid.id)


def button(option_id: str) -> dict:
    """One tap, in Meta's own payload shape."""
    return {
        "from": MOTHER,
        "id": "wamid.TAP",
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": option_id, "title": "Yes"}},
    }


def ids(messages) -> list[str]:
    out = []
    for m in messages:
        block = m.get("interactive", {})
        action = block.get("action", {})
        out += [b["reply"]["id"] for b in action.get("buttons", [])]
        for section in action.get("sections", []):
            out += [r["id"] for r in section.get("rows", [])]
    return out


def test_a_button_carries_the_state_it_was_sent_for(check):
    plain = as_messages([Reply("question", "Any fever?", {"options": YES_NO})])
    check("with no token the id is unchanged", ids(plain), ["yes", "no"])

    tagged = as_messages([Reply("question", "Any fever?", {"options": YES_NO})], "abc12345")
    check("with one, every id carries it", ids(tagged), ["abc12345.yes", "abc12345.no"])

    # A choice's options are matched by position, which is exactly the dangerous case: "1"
    # means "the first option of whatever question is live". The token is what makes it safe.
    choice = as_messages([Reply("choice", "Which child?", {"options": YES_NO})], "abc12345")
    check("a positional id carries it too", ids(choice), ["abc12345.1", "abc12345.2"])

    check("the answer is read back without it", whatsapp.text_of(button("abc12345.yes")), "yes")
    check("and the token is read on its own", tap_of(button("abc12345.yes")), "abc12345")
    check("a button from before this went in has none", tap_of(button("yes")), None)
    check("a typed message has none either", tap_of({"type": "text", "text": {"body": "yes"}}), None)
    # An option whose own id holds a full stop must not be cut in half: only eight hexadecimal
    # characters before the stop count as a token.
    check("a dotted option id is left alone", tap_of(button("button.no")), None)
    check("and is read whole", whatsapp.text_of(button("button.no")), "button.no")
    check("a near-miss token is not one", tap_of(button("abcdefgh.yes")), None)
    check("an id is never longer than WhatsApp allows", len(items.tagged("abc12345", "x" * 400)), 200)


def test_the_token_changes_when_the_question_does(check, tmp_path):
    store = SQLiteStore(tmp_path / "taps.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    signed_in(store, MOTHER)

    conv.handle("whatsapp", MOTHER, "hi")
    first = state_token(store.get_conversation("whatsapp", MOTHER))
    conv.handle("whatsapp", MOTHER, "yes")
    second = state_token(store.get_conversation("whatsapp", MOTHER))
    check("moving on gives a different token", first == second, False)

    same = {"stage": "asking", "pending": "fever", "child_id": "c1", "assessment_id": "a1"}
    check("the same state always gives the same token", state_token(same), state_token(dict(same)))
    check(
        "a different question gives a different token",
        state_token(same) == state_token({**same, "pending": "cough"}),
        False,
    )
    check("no state at all still gives one", len(state_token(None)), 8)


def test_a_stale_tap_is_not_taken_as_an_answer(check, tmp_path):
    store = SQLiteStore(tmp_path / "stale.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    signed_in(store, MOTHER)
    conv.handle("whatsapp", MOTHER, "hi")

    said = conv.stale_tap("whatsapp", MOTHER)
    check("the family is told which question is live", "already answered" in said[0].text, True)
    check("and only told - the question is not sent again", len(said), 1)

    rows = store.db.execute("SELECT text FROM message WHERE sender_id=? AND direction='in'", (MOTHER,)).fetchall()
    check(
        "the tap is kept on the record for staff",
        any("earlier question" in (r[0] or "") for r in rows),
        True,
    )


def test_a_stale_tap_after_the_check_has_finished(check, tmp_path):
    """No question is waiting once a check has finished, so the family is not asked to answer
    "the last question I sent"."""
    store = SQLiteStore(tmp_path / "done.db")
    conv = Chat(Conversation(e, store, require_enrolment=True))
    signed_in(store, MOTHER)
    store.save_conversation("whatsapp", MOTHER, stage="done", pending=None)
    said = conv.stale_tap("whatsapp", MOTHER)
    check("told the check has finished, and how to start again", "has finished" in said[0].text, True)
    check("not asked to answer a question", "last question" in said[0].text, False)
