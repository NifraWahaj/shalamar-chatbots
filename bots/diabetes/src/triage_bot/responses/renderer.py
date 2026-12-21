"""Turn an engine outcome into patient messages.

The renderer never decides anything clinical; it only looks up wording for
what the engine already decided. Every message passes through the output
guard (G3) before it is returned.

One patient, one triage decision (see decision_messages):
  Tier 3       one emergency message (+ "while you wait" steps when G1 / A3
               applies), so nothing dilutes it
  Tier 1 / 2 / 2-URGENT
               - the decision: the deciding rule's outcome only
               - what to do now: self-care from every triggered rule
               - get help sooner: escalation criteria more urgent than the
                 decision, and the Rescue 1122 list
  question     question text, with the clarification wording on a re-ask
"""

from dataclasses import dataclass, field
from typing import List, Optional

from .. import config, help_video
from ..questions.definitions import Question
from ..questions.mapper import presented_options
from ..rules import tiers
from ..rules.definitions import MESSAGE_PRECEDENCE, RULES_BY_ID
from ..safety.output_guard import guard
from ..state.models import PatientState
from . import templates as T
from ..speech import urdu as U


@dataclass
class Rendered:
    """Patient messages for one turn, plus the Urdu script spoken for each.

    speech[i] is the Urdu script for messages[i] (None = nothing to speak).
    voice[i] says how it joins a voice note (see speech.voice.group):
      "own"     its own voice note, sent right after the text
      "lead"    a short line spoken at the start of the next voice note
      "tail"    a short line spoken at the end of the previous voice note
    The English text is never changed by any of this.
    """
    messages: List[str] = field(default_factory=list)
    violations: List[dict] = field(default_factory=list)
    speech: List[Optional[str]] = field(default_factory=list)
    voice: List[str] = field(default_factory=list)
    question_speech: Optional[str] = None

    def add(self, text: str, fallback_tier: int = 0, speech: Optional[str] = None, voice: str = "own") -> None:
        g = guard(text, T.SAFE_FALLBACK[fallback_tier])
        self.messages.append(g.text)
        if g.text != text:
            # the guard replaced the message: speak the same safe fallback, never the original
            speech = U.SAFE_FALLBACK[fallback_tier]
        self.speech.append(speech)
        self.voice.append(voice)
        for v in g.violations:
            self.violations.append({**v, "original": text})


class LanguageMismatch(Exception):
    """The Urdu wording does not have the same parts as the English wording."""


def rule_block(rule_id: str, state: PatientState, steps_sent: bool = False) -> str:
    """The full advice for one rule as if it were the deciding rule (used by tests and the guard scan)."""
    card = T.CARDS[rule_id]
    parts = [_decision_text(card, state)] + card.actions(state, steps_sent)
    return "\n\n".join(p for p in parts if p)


def _prec(rid: str) -> int:
    return MESSAGE_PRECEDENCE.index(rid) if rid in MESSAGE_PRECEDENCE else 99


def _decision_text(card, state: PatientState) -> str:
    body = " ".join(x for x in (card.reason(state), card.where(state)) if x).strip()
    return card.head + ("\n\n" + body if body else "")


def _interim(outcome, state: PatientState, already: set, langs) -> List[tuple]:
    if "hypo_steps" in already or not ({"A1", "A1-U"} & set(outcome.triggered)):
        return []
    if state.get("hypo_treated_3x_still_low").value == "true":
        return []
    already.add("hypo_steps")
    return [tuple(L.interim_hypo(state) for L in langs)]


def interim_messages(outcome, state: PatientState, already: set) -> List[str]:
    """First aid that must not wait for the remaining questions. It is not a triage decision.

    Only one case: the hypo self-treatment steps once A1 applies (approved A1:
    ask the gate question first, then walk the patient through self-treatment).
    """
    return [t[0] for t in _interim(outcome, state, already, (T,))]


def interim_pairs(outcome, state: PatientState, already: set) -> List[tuple]:
    """interim_messages with the Urdu script for each: [(english, urdu)]."""
    return _interim(outcome, state, already, (T, U))


def _parallel(lists: List[list]) -> List[tuple]:
    if len({len(x) for x in lists}) > 1:
        raise LanguageMismatch(f"part counts differ: {[len(x) for x in lists]}")
    return list(zip(*lists))


def _compose(outcome, state: PatientState, already, langs) -> List[tuple]:
    """Build the decision bubbles in every language at once.

    langs[0] is English. Ordering, de-duplication and "is there anything to
    add" are all decided on the English text, and the other languages follow
    part for part, so each language has exactly the same bubbles.
    """
    primary = outcome.primary_rule
    g4 = bool(outcome.via and outcome.via.startswith("G4"))
    prefix = tuple(((L.UNCERTAIN_PREFIX + "\n\n") if g4 else "") for L in langs)
    if outcome.tier == tiers.EMERGENCY:
        return [tuple(prefix[i] + L.emergency_text(primary, outcome.triggered) for i, L in enumerate(langs))]

    others = sorted((r for r in outcome.reported if r != primary and RULES_BY_ID[r].tier < tiers.EMERGENCY),
                    key=lambda r: (-RULES_BY_ID[r].tier, _prec(r)))
    order = [primary] + others
    rank = T.CARDS[primary].rank

    decision = [prefix[i] + _decision_text(L.CARDS[primary], state) for i, L in enumerate(langs)]
    also = []
    for r in others:
        lines = tuple(L.CARDS[r].also(state) for L in langs)
        if lines[0] and lines[0] not in [a[0] for a in also]:
            if not all(lines):
                raise LanguageMismatch(f"{r}: 'also' line missing in a language")
            also.append(lines)
    if also:
        decision = [d + "\n\n" + L.ALSO_HEAD + "\n" + "\n".join("- " + a[i] for a in also)
                    for i, (d, L) in enumerate(zip(decision, langs))]
    msgs = [tuple(decision)]

    steps_sent = "hypo_steps" in already
    for r in [r for r in order if r in ("A1-U", "A1")] + [r for r in order if r not in ("A1-U", "A1")]:
        for act in _parallel([L.CARDS[r].actions(state, steps_sent) for L in langs]):
            if act[0] not in [m[0] for m in msgs]:
                msgs.append(act)

    sooner = []
    for r in order:
        for esc in _parallel([list(L.CARDS[r].escalations) for L in langs]):
            if len({e[0] for e in esc}) > 1:
                raise LanguageMismatch(f"{r}: escalation ranks differ")
            if esc[0][0] < rank and esc[0][1] not in [s[0] for s in sooner]:
                sooner.append(tuple(e[1] for e in esc))
    scenarios = {RULES_BY_ID[r].scenario for r in order}
    keys = [k for k in ("A", "B", "C", "D") if k in scenarios]
    if "D2-SAMEDAY" in order:
        keys.append("D2")
    tail = []
    for i, L in enumerate(langs):
        parts = []
        if sooner:
            parts.append(L.SOONER_HEAD + "\n" + "\n".join(L.sooner_line(s[i]) for s in sooner))
        if keys:
            parts.append(L.safety_net(keys))
        tail.append("\n\n".join(parts))
    if tail[0]:
        msgs.append(tuple(tail))
    return msgs


def decision_messages(outcome, state: PatientState, already: set = frozenset()) -> List[str]:
    """ONE triage decision, rendered as consistent chat bubbles.

      1. the decision: the deciding rule's outcome only (level, timeframe,
         where, why). Other triggered rules never add a competing outcome; if
         they need something checked, it is listed as "at the same visit".
      2. what to do now: self-care actions from every triggered rule
      3. get help sooner: the approved escalation criteria that are MORE
         urgent than the decision, and the Rescue 1122 list

    The first returned message is always the decision itself.
    """
    return [t[0] for t in _compose(outcome, state, already, (T,))]


def decision_pairs(outcome, state: PatientState, already: set = frozenset()) -> List[tuple]:
    """decision_messages with the Urdu script for each bubble: [(english, urdu)].

    If the Urdu wording ever fails to line up with the English part for part,
    the English bubbles are returned unchanged with no Urdu (no voice note)
    rather than risk speaking a different message.
    """
    try:
        return _compose(outcome, state, already, (T, U))
    except LanguageMismatch:
        return [(t[0], None) for t in _compose(outcome, state, already, (T,))]


def question_payload(question: Question, state: PatientState, clarification: bool) -> dict:
    """Structured question for the web UI and API. No internal fields."""
    text = question.text
    if clarification and question.clarify_text:
        text = question.clarify_text
    if "{pending_value}" in text:
        pending = state.glucose_pending or {}
        text = text.replace("{pending_value}", f"{pending.get('value', 0):g}" if pending else "that number")
    shown = presented_options(question, state)
    if not config.SHOW_FREE_TEXT_OPTION:
        # hide the free-text option everywhere it would be displayed or numbered
        shown = [o for o in shown if o.id != "other"]
    payload = {
        "id": question.id,
        "text": text,
        "kind": question.kind,
        "options": [{"id": o.id, "label": o.label} for o in shown],
    }
    if question.kind == "glucose":
        payload["input"] = {"type": "glucose", "placeholder": question.input_hint,
                            "units": ["mg/dL", "mmol/L"], "default_unit": "mg/dL"}
    return payload


def question_as_text(payload: dict) -> str:
    """Plain-text version for WhatsApp: numbered options."""
    lines = [payload["text"]]
    video = ["", help_video.WA_HINT] if help_video.offered_for(payload["id"]) else []
    if payload["kind"] == "glucose":
        lines.append(T.TEXT_REPLY_HINT_GLUCOSE)
        return "\n".join(lines + video)
    if payload["kind"] == "multi":
        lines.append(T.MULTI_HINT)
    for i, o in enumerate(payload["options"], 1):
        lines.append(f"{i}. {o['label']}")
    lines.append(T.TEXT_REPLY_HINT_MULTI if payload["kind"] == "multi" else T.TEXT_REPLY_HINT_SINGLE)
    return "\n".join(lines + video)
