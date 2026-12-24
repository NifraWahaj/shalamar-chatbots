"""
No profile or history questions: long-term illness, daily medicine,
allergies, weight and height do not change the triage and parents read them differently, so
the check starts straight away and the profile is never offered or reminded.

    uv run pytest tests/features/test_no_profile.py
"""

from helpers import CH, e, run_to_outcome

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.store import SQLiteStore


def texts(replies):
    return " ".join(r.text or "" for r in replies).lower()


def test_no_profile(check, tmp_path):
    store = SQLiteStore(tmp_path / "np.db")
    conv = Conversation(e, store, require_enrolment=False)

    out = run_to_outcome(conv, "a", {})
    check("a home-care result ends the chat: no profile offer", store.get_conversation(CH, "a")["stage"], "done")
    check("and the profile is not mentioned", "profile" in texts(out), False)

    # The child picked: the first question is what brought them, with no offer before it.
    conv.handle(CH, "a", "hi")
    first = conv.handle(CH, "a", "yes")
    check(
        "picking the child goes straight into the check", first[-1].text, "What has brought you here about Sara today?"
    )
    check("with no buttons to fill in a profile", first[-1].data.get("options"), None)

    # "profile" is no longer a command.
    conv.handle(CH, "a", "restart")
    conv.handle(CH, "a", "yes")
    conv.handle(CH, "a", "no")  # an answer, so the check is under way
    out = conv.handle(CH, "a", "profile")
    check("typing 'profile' does not start the profile questions", "boy or a girl" in texts(out), False)
