"""The platform's shared emergency check (src/shalamar/emergencies.py) with the Paediatrics chatbot:
its own reply, or the platform's where the words are not its own. The shared words here are made up.

    uv run pytest tests/features/test_shared_emergency_in_a_check.py
"""

import pytest
from test_emergency_while_code_waits import _emergency, family  # noqa: F401 - the fixture

from shalamar import emergencies
from shalamar.router import EMERGENCY, EMERGENCY_ALERT
from shalamar_paediatrics.rules.engine import Engine

REAL_WORDS = emergencies.words


@pytest.fixture(autouse=True)
def made_up(monkeypatch):
    monkeypatch.setattr(emergencies, "words", lambda: (frozenset({"not breathing", "purple smoke"}), frozenset()))


def test_its_own_reply_and_one_alert(check, family):  # noqa: F811
    _conv, _router, say, sign_up, _reissue, alerts = family
    sign_up()
    before = len(alerts())
    said = say("she is not breathing")
    check("the children's own words", (_emergency(said), EMERGENCY["reply"] in said), (True, False))
    check("one alert, not two", len(alerts()) - before, 1)


def test_the_platforms_reply_leaves_the_check_open(check, family):  # noqa: F811
    conv, _router, say, sign_up, _reissue, _alerts = family
    sign_up()
    before = conv.store.get_conversation("whatsapp", "923000007001")
    check("the platform's", say("purple smoke"), [EMERGENCY["reply"]])
    after = conv.store.get_conversation("whatsapp", "923000007001")
    check("still on the same question", (after["stage"], after["pending"]), (before["stage"], before["pending"]))
    raised = [a for a in conv.store.platform.alerts() if a["title"] == EMERGENCY_ALERT]
    check("one alert, with the words", [a["detail"] for a in raised], ["purple smoke"])


def test_every_emergency_word_of_its_own_is_shared(check, monkeypatch):
    monkeypatch.setattr(emergencies, "words", REAL_WORDS)
    own = Engine().rules["emergency"]
    missed = [w for w in (*own["phrases"], *own["whole_message"]) if not emergencies.found(w)]
    check("so it is answered at the menu too", missed, [])


def test_every_shared_emergency_word_is_its_own(check):
    """A word added only to the shared list would get the platform's reply and leave the check open."""
    own = {emergencies._plain(w) for w in Engine().rules["emergency"]["phrases"]}
    check("so its own reply closes the check", sorted(REAL_WORDS()[0] - own), [])
