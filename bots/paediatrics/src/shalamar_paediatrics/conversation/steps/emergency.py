"""An emergency told in the family's own words, or by an impossible breath count: answered at once, with
staff alerted and the check closed as an emergency."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace

from shalamar.replies import Reply
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.symptoms import _out_of_scope_quote
from shalamar_paediatrics.store import Place
from shalamar_paediatrics.wording.results import _emergency_result
from shalamar_paediatrics.words import say


def typed(turn: Turn, text: str) -> list[Reply] | None:
    """An emergency typed in the chat ("not breathing"): the emergency reply, and staff are
    alerted, also before the consent and while a doctor is talking with them. None if it is not one."""
    if turn.unregistered():
        # A number nobody registered gets only the "please register" reply, even for an
        # emergency, and raises no staff alert.
        return None
    emergency = stated(turn, text)
    if not emergency:
        return None
    # The family's words, in their own history; not before they have agreed to the consent.
    words = "" if turn.before_consent() else text[:120]
    turn.audit("emergency_bypass", words=words)
    # Staff are alerted as for any emergency ("not breathing" once got the emergency reply
    # and no alert). One alert per check under way, or per hour otherwise, so a parent
    # typing it three times raises it once.
    now_state: Place = turn.place() or {}
    aid = now_state.get("assessment_id")
    active = aid is not None and turn.store.assessment_active(aid)
    turn.alert(
        "emergency",
        "Emergency: the family wrote an emergency in the chat",
        now_state if active else {"child_id": now_state.get("child_id")},
        level="bad",
        key=f"emergency:{aid}" if active else f"emergency_words:{turn.sender_id}:{datetime.now(UTC):%Y%m%d%H}",
    )
    # Only a check still under way is closed as an emergency: a finished one keeps its own
    # findings (a new emergency is a new episode, raised by the alert above).
    if active:
        close(turn)
    turn.clear()
    return emergency


def stated(turn: Turn, text: str) -> list[Reply] | None:
    """An immediate emergency stated in the message, if there is one."""
    block = turn.engine.rules.get("emergency", {})
    phrases = block.get("phrases", [])
    if not phrases or not text:
        return None
    t = " ".join(text.lower().replace("-", " ").replace("’", "'").split())
    whole = t.strip(" !.?۔؟")
    # Whole words, so a short Roman Urdu phrase is not found inside a longer word.
    found = next((p for p in phrases if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", t)), None)
    if found is None and whole not in block.get("whole_message", []):
        return None
    said = found or whole
    return [
        _emergency_result(
            turn.engine,
            turn.name_now(),
            [turn.engine.rules["result"]["you_told_us"].format(quote=said)],
            list(block.get("extra", [])),
        )
    ]


def close(turn: Turn) -> None:
    """An emergency told at once ends the check under way as an emergency, so the case shows
    its outcome on the staff pages rather than "in progress" for good."""
    state = turn.place()
    aid = state.get("assessment_id") if state else None
    if not aid:
        return
    result = SimpleNamespace(colour="pink", action=turn.engine.tiers["pink"]["action"], escalated=False, findings=[])
    turn.store.complete_assessment(aid, result, turn.engine.version)


def end(turn: Turn, why: str, extra: list[str] | None = None) -> list[Reply]:
    """The check ends here as an emergency, with the reason in plain words."""
    name = turn.name_now()
    close(turn)
    turn.clear()
    return [_emergency_result(turn.engine, name, [why], extra)]


def too_few_breaths(turn: Turn, state: Place, pending: str, counted: float) -> list[Reply]:
    """A counted breathing rate below the bottom of the range: answered as an emergency.

    Said with the emergency wording already in the rulebook, rather than a new line, so a
    child whose parent typed "0" and one whose parent typed "not breathing" are told the
    same thing in the same words, in Urdu as well as English.
    """
    block = turn.engine.rules.get("emergency", {})
    detail = f"{state.get('assessment_id')} {pending} counted {counted:g}"
    turn.audit("too_few_breaths", detail=detail)
    turn.alert(
        "emergency",
        "Emergency: a breathing rate below the countable range",
        state,
        level="bad",
        key=f"emergency:{state.get('assessment_id')}",
    )
    name = turn.name_now()
    why = turn.engine.rules["result"]["too_few_breaths"].format(name=name or say("child.unnamed"))
    return end(turn, why, list(block.get("extra", [])))


def injury(turn: Turn, state: Place, text: str) -> list[Reply] | None:
    """An injury, burn, bite, poisoning or swallowed object in the first message: an
    emergency at once, with no questions. The parent's words are kept on
    the assessment for staff, who are alerted as for any emergency."""
    block = turn.engine.rules.get("injury")
    quote = _out_of_scope_quote(text, block["words"], 80) if block else None
    if not quote:
        return None
    turn.audit("injury_emergency", words=quote)
    turn.alert(
        "emergency",
        "Emergency: an injury in the first message",
        state,
        level="bad",
        key=f"emergency:{state.get('assessment_id')}",
    )
    return end(turn, turn.engine.rules["result"]["you_told_us"].format(quote=quote))
