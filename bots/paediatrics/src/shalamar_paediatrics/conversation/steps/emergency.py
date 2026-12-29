"""An emergency told in the family's own words, or by an impossible breath count: answered at once, with
staff alerted and the check closed as an emergency."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from types import SimpleNamespace

from shalamar import danger, signup
from shalamar.replies import Reply
from shalamar.typed import phrase_with
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.paths import KNOWLEDGE
from shalamar_paediatrics.reading import dataset
from shalamar_paediatrics.rules.logic import Rules
from shalamar_paediatrics.store import Place
from shalamar_paediatrics.wording.results import _emergency_result
from shalamar_paediatrics.words import say

# Emergencies as families word them, read by the platform's pattern reader (src/shalamar/danger.py).
PATTERNS = KNOWLEDGE / "danger_patterns.yaml"

# An answer that begins with "no", and "no, but he fell": what follows can still be an injury.
_NO = re.compile(r"\W*(ji\s+|جی\s+)?(no|nope|nahi|nahin|nai|نہیں)(?!\w)", re.IGNORECASE)
_BUT = re.compile(r"(?<!\w)(but|lekin|magar|لیکن|مگر)(?!\w)", re.IGNORECASE)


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
    tell_staff(turn, "Emergency: the family wrote an emergency in the chat")
    close(turn)
    turn.clear()
    return emergency


def tell_staff(turn: Turn, title: str) -> None:
    """Staff are alerted as for any emergency ("not breathing" once got the emergency reply and no
    alert). One alert per check under way, or per hour otherwise, so a parent typing it three times
    raises it once."""
    state: Place = turn.place() or {}
    aid = state.get("assessment_id")
    active = aid is not None and turn.store.assessment_active(aid)
    turn.alert(
        "emergency",
        title,
        state if active else {"child_id": state.get("child_id")},
        level="bad",
        key=f"emergency:{aid}" if active else f"emergency_words:{turn.sender_id}:{datetime.now(UTC):%Y%m%d%H}",
    )


def stated(turn: Turn, text: str) -> list[Reply] | None:
    """An immediate emergency stated in the message, if there is one."""
    block = turn.engine.rules.get("emergency", {})
    phrases = block.get("phrases", [])
    if not phrases or not text:
        return None
    t = " ".join(text.lower().replace("-", " ").replace("’", "'").split())
    whole = t.strip(" !.?۔؟")
    # Whole words, so a short Roman Urdu phrase is not found inside a longer word.
    found = next(
        (p for p in phrases if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", t) and danger.still_said(t, p)), None
    )
    found = found or danger.phrase(text, PATTERNS)  # as families word it
    found = found or dataset.emergency(text)  # a danger phrase of the Maaboli dataset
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
    its outcome on the staff pages rather than "in progress" for good. A finished check keeps its own
    findings: a new emergency is a new episode, raised by the alert."""
    state = turn.place()
    aid = state.get("assessment_id") if state else None
    if not aid or not turn.store.assessment_active(aid):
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
        "Emergency result",
        state,
        level="bad",
        key=f"emergency:{state.get('assessment_id')}",
    )
    name = turn.name_now()
    why = turn.engine.rules["result"]["too_few_breaths"].format(name=name or say("child.unnamed"))
    return end(turn, why, list(block.get("extra", [])))


def injury(turn: Turn, text: str) -> list[Reply] | None:
    """An injury, burn, bite, poisoning or swallowed object, written at any step: an emergency at once,
    with no more questions. The parent's words are kept on the check for staff, who are alerted as for
    any emergency. Not while a doctor is talking with them: the doctor reads it."""
    block = turn.engine.rules.get("injury")
    if not block or turn.unregistered() or turn.store.doctor_active(turn.channel, turn.sender_id):
        return None
    state: Place = turn.place() or {}
    quote = phrase_with(text, block["words"], aside=ordinary(block, state.get("stage"), text))
    if not quote:
        return None
    agreed = not turn.before_consent()  # before the consent, their words are not kept
    aid = state.get("assessment_id")
    if agreed and aid and turn.store.assessment_active(aid):
        turn.store.add_parent_words(aid, text)
    turn.audit("injury_emergency", words=quote if agreed else "")
    tell_staff(turn, "Emergency: the family wrote about an injury")
    return end(turn, turn.engine.rules["result"]["you_told_us"].format(quote=quote))


def ordinary(block: Rules, stage: str | None, text: str) -> list[str]:
    """The phrases that hold an injury word and are not one, at this step (rulebook, `injury`)."""
    if stage == "opening":
        return []  # what is wrong today: every word counts
    aside = list(block.get("not_these", []))
    if stage in ("asking", "checkin"):
        aside += block.get("not_these_when_asking", [])
    if stage == "harm_check" and _NO.match(text) and not _BUT.search(text):
        aside += block.get("not_these_when_denied", [])
    return aside


def injury_in_sign_up(turn: Turn, text: str) -> list[Reply] | None:
    """The same while this chatbot's own language, voice notes or consent question is waiting. At any other time
    the message may be for another chatbot, so it is read only once it reaches this one."""
    waiting = (turn.store.signup_asking(turn.sender_id) or "").removeprefix(signup.CONSENT).removeprefix(signup.VOICE)
    if waiting not in (PROGRAMME, signup.LANGUAGE, f"{signup.LANGUAGE}:{PROGRAMME}"):
        return None
    return injury(turn, text)
