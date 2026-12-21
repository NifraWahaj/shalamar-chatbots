"""One patient turn, end to end.

    patient input
      -> restart?                          (reset state, keep audit)
      -> G2 medicine-dose check            (scope message; triage continues)
      -> button / checkbox answer          -> questions/mapper.py (no model)
         or typed reply matching an option -> questions/mapper.py (no model)
         or a typed meter reading          -> readings/glucose.py (no model)
         or free text / "Other"            -> nlu/extractor.py (facts only)
                                              + readings/glucose.py for a
                                              volunteered reading
      -> apply facts / reading to state    -> state/manager.py (history kept)
      -> run the deterministic engine      -> engine/triage.py (all rules, every turn)
      -> render wording + output guard     -> responses/, safety/output_guard.py
      -> audit record for the turn

The orchestrator wires modules together. It contains no clinical criteria.
"""

import re
import threading
import time
from dataclasses import dataclass, field
from typing import List, Optional

from .engine.triage import run_triage
from .nlu.extractor import HybridExtractor
from .questions.definitions import QUESTIONS_BY_ID
from .questions.mapper import ReadingUpdate, map_answer, parse_typed_answer
from .readings.glucose import extract_from_free_text
from .responses import templates as T
from . import config
from . import help_video
from .responses import rationale as R
from .responses.renderer import Rendered, decision_pairs, interim_pairs, question_payload
from .speech import urdu as U
from .speech import voice as V
from .rules import tiers
from .safety.global_rules import detect_dose_request
from .safety.output_guard import scan
from .session.manager import PendingQuestion, Session, SessionStore
from .state.manager import Fact, apply_facts, apply_reading
from .state.models import Tri

RESTART_WORDS = {"restart", "start over", "start again", "new chat", "reset", "begin again", "new check"}
READING_QUESTIONS = ("glucose_value", "glucose_unit")


@dataclass
class UserInput:
    text: Optional[str] = None
    question_id: Optional[str] = None  # the question the buttons belonged to
    option_ids: List[str] = field(default_factory=list)
    other_text: Optional[str] = None  # typed text for "Other / type your answer"
    message_id: Optional[str] = None  # used to ignore duplicate webhook deliveries


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


class Orchestrator:
    def __init__(self, store: Optional[SessionStore] = None, nlu: Optional[HybridExtractor] = None,
                 voice=None):
        self.store = store or SessionStore()
        self.nlu = nlu or HybridExtractor()
        self.voice = voice  # optional speech.audio.VoiceStore (Urdu voice notes)
        self._lock = threading.RLock()

    # --------------------------------------------------------------------
    def handle(self, session_id: str, inp: UserInput) -> dict:
        with self._lock:
            return self._handle(self.store.get_or_create(session_id), inp)

    def _handle(self, s: Session, inp: UserInput) -> dict:
        if inp.message_id and inp.message_id in s.processed_ids:
            return {"session_id": s.session_id, "messages": [], "question": None,
                    "decision_made": s.last_decision is not None, "duplicate": True}
        if inp.message_id:
            s.processed_ids.add(inp.message_id)
        if s.greeted and not inp.option_ids and help_video.available() and help_video.is_request(inp.text):
            return self._video_reply(s, inp)

        s.turn += 1
        s.updated = time.time()
        text = (inp.text or "").strip()
        rec = {
            "turn": s.turn,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "message": self._describe_input(s, inp),
            "input": {"text": inp.text, "question_id": inp.question_id, "option_ids": list(inp.option_ids),
                      "other_text": inp.other_text},
            "events": [],
        }
        out = Rendered()
        if not s.greeted:
            for i, line in enumerate(T.INTRO):
                out.add(line, speech=U.INTRO[i], voice="lead" if i < len(T.INTRO) - 1 else "own")
            s.greeted = True

        facts: List[Fact] = []
        answered = None
        nlu_out = None
        scope = False
        reading: Optional[ReadingUpdate] = None
        changes = []

        if text and _norm(text) in RESTART_WORDS and not inp.option_ids:
            s.reset()
            out.add(T.RESTARTED, speech=U.RESTARTED, voice="lead")
            rec["events"].append("restart: state and question history cleared")
        else:
            raw_text = " ".join(t for t in (text, inp.other_text or "") if t)
            pattern = detect_dose_request(raw_text)
            if pattern:
                scope = True
                rec["events"].append(f"G2 medicine dose / start / stop request detected (pattern: {pattern})")

            answer_facts, free_text, answered, reading = self._map_input(s, inp, text, rec)
            facts.extend(answer_facts)
            if free_text:
                nlu_out = self.nlu.extract(free_text, answered.text if answered else None)
                merged = nlu_out.merged
                if merged.dose_request and not scope:
                    scope = True
                    rec["events"].append("G2 medicine dose request flagged by NLU")
                facts.extend(Fact(v, val, "nlu", f"nlu:{merged.extractor}") for v, val in merged.facts.items())
                if reading is None:
                    found = extract_from_free_text(free_text)
                    if found.status == "reading":
                        reading = ReadingUpdate("record", found.reading, note="volunteered in free text")
                    elif found.status == "needs_unit":
                        reading = ReadingUpdate("need_unit", pending={"value": found.value, "raw": free_text},
                                                note="volunteered in free text; unit unclear")

            changes = apply_facts(s.state, facts, s.turn)
            changes += self._apply_reading(s, reading, answered, rec, out)
            s.history.reset_for_variables([c.variable for c in changes if c.variable != "glucose_reading"])
            if answered is not None:
                asked_vars = self._asked_variables(s, answered)
                settled = any(s.state.get(v) != Tri.UNKNOWN for v in asked_vars) or (
                    reading is not None and reading.action in ("record", "none", "need_unit"))
                # "I don't know" is a complete answer where the question accepts it:
                # recorded as UNKNOWN, never re-asked, never escalated by G4
                said_not_sure = any(f.kind == "answer" and f.value == Tri.UNKNOWN and f.variable in asked_vars
                                    for f in facts)
                if not settled and answered.accept_unknown and said_not_sure:
                    s.history.record_accepted_unknown(answered.id)
                    rec["events"].append(f"question {answered.id} answered 'not sure': recorded as UNKNOWN, not re-asked")
                    settled = True
                # a medicine-dose question in place of an answer is not an unclear answer
                if not settled and not scope:
                    s.history.record_unresolved(answered.id)
                    rec["events"].append(f"question {answered.id} not settled by this reply")
                    if answered.id in ("glucose_access",) + READING_QUESTIONS and \
                            s.history.is_exhausted(answered.id) and s.state.glucose is None:
                        # a reading we cannot read is the same as no reading: the
                        # approved no-meter routes apply (A1 on symptoms, B1)
                        changes += apply_reading(s.state, None, "answer:glucose_value(unreadable)", s.turn)
                        out.add(T.READING_UNREADABLE_GAVE_UP, speech=U.READING_UNREADABLE_GAVE_UP, voice="lead")
                        rec["events"].append("reading could not be read after clarification: no reading used")
            rec["state_changes"] = [c.to_dict() for c in changes]

        if scope:
            out.add(T.SCOPE_MEDICINES, speech=U.SCOPE_MEDICINES)

        outcome = run_triage(s.state, s.history)
        had_decision = s.last_decision is not None
        question = None
        decision_index = None
        rationale = None

        if outcome.kind == "question":
            sel = outcome.selection
            for m, spoken in interim_pairs(outcome, s.state, s.interim_shown):
                out.add(m, fallback_tier=tiers.HOME, speech=spoken)
            if had_decision and sel.purpose == "resolve" and not sel.is_clarification:
                out.add(T.MORE_INFO_PREFIX, speech=U.MORE_INFO_PREFIX, voice="lead")
            question = self._present(s, sel, out)
        else:
            s.pending = None
            decision = outcome.decision_dict() or {"tier": None, "tier_label": tiers.label(0), "rule_id": None,
                                                   "reason_code": "no_matching_rule", "via": "rules"}
            key = (decision["tier"], decision["rule_id"], decision["via"])
            prev = s.last_decision
            if prev is not None and (prev["tier"], prev["rule_id"], prev["via"]) == key:
                if answered is not None and answered.id == "glucagon":
                    has = s.state.get("has_glucagon") == Tri.TRUE
                    out.add(T.GLUCAGON_YES if has else T.GLUCAGON_NO, fallback_tier=tiers.EMERGENCY,
                            speech=U.GLUCAGON_YES if has else U.GLUCAGON_NO)
                else:
                    out.add(T.UNCHANGED, speech=U.UNCHANGED)
            else:
                if had_decision:
                    out.add(T.UPDATED_PREFIX, speech=U.UPDATED_PREFIX, voice="lead")
                decision_index = len(out.messages)  # the first decision bubble carries "Why this decision?"
                rationale = R.build(outcome, s.state)
                if outcome.kind == "decision":
                    for m, spoken in decision_pairs(outcome, s.state, s.interim_shown):
                        out.add(m, fallback_tier=outcome.tier, speech=spoken)
                    if outcome.tier != tiers.EMERGENCY:
                        out.add(T.CLOSING, speech=U.CLOSING, voice="tail")
                else:
                    out.add(T.NO_MATCHING_RULE, speech=U.NO_MATCHING_RULE)
                    out.add(T.CLOSING, speech=U.CLOSING, voice="tail")
            s.last_decision = decision
            if outcome.follow_up is not None:
                question = self._present(s, outcome.follow_up, out)

        voice_msgs, voice_q = V.group(out.speech, out.voice, out.question_speech if question else None)

        rec.update({
            "answered_question": answered.id if answered else None,
            "extracted_facts": {f.variable: f.value.value for f in facts},
            "fact_sources": [f.to_dict() for f in facts],
            "reading_update": reading.to_dict() if reading else None,
            "glucose_reading": s.state.glucose.to_dict() if s.state.glucose else None,
            "nlu": nlu_out.to_dict() if nlu_out else None,
            "nlu_mode": self.nlu.mode,
            "scope_boundary": "medicine_dose_refused" if scope else None,
            **outcome.to_dict(),
            "question_history": s.history.to_dict(),
            "state_known": s.state.known(),
            "patient_messages": list(out.messages),
            "question_shown": question,
            "guard_violations": out.violations,
            "rationale": rationale,
            "urdu_voice_notes": {"after_messages": voice_msgs, "after_question": voice_q},
        })
        rec.setdefault("state_changes", [])
        s.audit.append(rec)

        reply = {
            "session_id": s.session_id,
            "messages": out.messages,
            "question": question,
            "decision_made": outcome.kind != "question",
        }
        if rationale is not None and config.SHOW_DECISION_RATIONALE:
            reply["decision_index"] = decision_index
            reply["rationale"] = rationale
        if question and help_video.offered_for(question["id"]):
            reply["help_video"] = help_video.info()  # optional tutorial offered next to the meter questions
        if config.URDU_VOICE_NOTES:
            # accessibility only: an Urdu voice note after a message / the question.
            # The voice store turns each script into audio, or drops it if it can't.
            reply["audio"] = [{"text": v} if v else None for v in voice_msgs]
            reply["question_audio"] = {"text": voice_q} if voice_q else None
            if self.voice is not None:
                self.voice.attach(reply)
        # optional persistence: the in-memory store has no persist(), so this
        # is a no-op unless a database-backed store is in use
        persist = getattr(self.store, "persist", None)
        if persist is not None:
            persist(s, rec, reply, inp)
        return reply

    # --------------------------------------------------------------------
    def _video_reply(self, s: Session, inp: UserInput) -> dict:
        """The patient asked for the glucometer video (WhatsApp "VIDEO", or typed in the web chat).

        Help only: no answer is mapped, no fact or reading is recorded, the
        question history is not touched and no rule is run. The open question
        (if any) is sent again exactly as it was shown.
        """
        s.turn += 1
        s.updated = time.time()
        out = Rendered()
        out.add(help_video.SENT, speech=help_video.SENT_UR, voice="lead")
        question = None
        if s.pending is not None:
            q = QUESTIONS_BY_ID[s.pending.question_id]
            question = question_payload(q, s.state, s.pending.clarification)
            out.question_speech = V.question_script(question, s.pending.clarification, s.state)
        voice_msgs, voice_q = V.group(out.speech, out.voice, out.question_speech if question else None)
        prev = s.audit[-1] if s.audit else {}
        rec = dict(prev)  # same state, rules and decision as the previous turn: nothing clinical changed
        rec.update({
            "turn": s.turn,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "message": self._describe_input(s, inp),
            "input": {"text": inp.text, "question_id": inp.question_id, "option_ids": list(inp.option_ids),
                      "other_text": inp.other_text},
            "events": ["glucometer tutorial video requested: video sent, open question re-sent unchanged; "
                       "no answer recorded, no rule evaluated"],
            "answered_question": None, "extracted_facts": {}, "fact_sources": [], "reading_update": None,
            "nlu": None, "scope_boundary": None, "state_changes": [], "guard_violations": [],
            "patient_messages": list(out.messages), "question_shown": question, "rationale": None,
            "help_video_sent": help_video.VIDEO_FILE,
            "urdu_voice_notes": {"after_messages": voice_msgs, "after_question": voice_q},
        })
        s.audit.append(rec)
        reply = {"session_id": s.session_id, "messages": out.messages, "question": question,
                 "decision_made": s.last_decision is not None and question is None,
                 "video": help_video.info()}
        if question and help_video.offered_for(question["id"]):
            reply["help_video"] = help_video.info()
        if config.URDU_VOICE_NOTES:
            reply["audio"] = [{"text": v} if v else None for v in voice_msgs]
            reply["question_audio"] = {"text": voice_q} if voice_q else None
            if self.voice is not None:
                self.voice.attach(reply)
        persist = getattr(self.store, "persist", None)
        if persist is not None:
            persist(s, rec, reply, inp)
        return reply

    def _present(self, s: Session, sel, out: Rendered) -> dict:
        question = question_payload(sel.question, s.state, sel.is_clarification)
        q_violations = scan(question["text"]) + [v for o in question["options"] for v in scan(o["label"])]
        if q_violations:
            out.violations.extend(q_violations)
            question["text"] = "Please choose one of the options below."
        out.question_speech = V.question_script(question, sel.is_clarification, s.state, bool(q_violations))
        if sel.is_clarification:
            out.add(T.CLARIFY_PREFIX, speech=U.CLARIFY_PREFIX, voice="lead")
        elif sel.question.lead_in and sel.question.id not in s.leads_shown:
            # one short line when a new group of questions starts
            out.add(sel.question.lead_in, speech=V.lead_in(sel.question.id), voice="lead")
            s.leads_shown.add(sel.question.id)
        s.pending = PendingQuestion(sel.question.id, [o["id"] for o in question["options"]],
                                    sel.is_clarification)
        s.history.record_asked(sel.question.id)
        return question

    def _apply_reading(self, s: Session, reading: Optional[ReadingUpdate], answered, rec: dict, out: Rendered):
        if reading is None:
            return []
        src = f"answer:{answered.id}" if answered is not None and answered.id in READING_QUESTIONS \
            else "parser:free_text"
        rec["events"].append(f"glucose: {reading.action} ({reading.note})" if reading.note
                             else f"glucose: {reading.action}")
        if reading.action == "record":
            changes = apply_reading(s.state, reading.reading, src, s.turn)
            ack = T.reading_ack(s.state)
            if ack:
                out.add(ack, speech=U.reading_ack(s.state), voice="lead")
            return changes
        if reading.action == "none":
            changes = apply_reading(s.state, None, src, s.turn)
            unit = answered is not None and answered.id == "glucose_unit"
            out.add(T.READING_UNIT_UNKNOWN if unit else T.READING_NONE,
                    speech=U.READING_UNIT_UNKNOWN if unit else U.READING_NONE, voice="lead")
            return changes
        if reading.action == "need_unit":
            s.state.glucose_pending = reading.pending
            ch = s.state.set("glucose_unit_unclear", Tri.TRUE, source=src, turn=s.turn)
            return [ch] if ch else []
        return []

    def _map_input(self, s: Session, inp: UserInput, text: str, rec: dict):
        """Return (answer facts, free text for NLU or None, question answered or None, reading update)."""
        pending = s.pending
        q = QUESTIONS_BY_ID.get(pending.question_id) if pending else None
        shown = [q.option(oid) for oid in pending.shown_option_ids] if q else []
        shown = [o for o in shown if o is not None]

        if inp.option_ids:
            if q is not None and inp.question_id in (None, q.id):
                mapped = map_answer(q, shown, inp.option_ids, inp.other_text, state=s.state)
                return mapped.facts, mapped.free_text, q, mapped.reading
            # a click on an old question: its options may no longer be valid
            rec["events"].append(f"ignored options for question {inp.question_id} (not the current question)")
            free = " ".join(t for t in (text, inp.other_text or "") if t) or None
            return [], free, None, None

        if not text:
            return [], None, None, None
        if q is not None:
            ids = parse_typed_answer(q, shown, text)
            if ids:
                rec["events"].append(f"typed reply matched option(s) {ids} of {q.id}")
                mapped = map_answer(q, shown, ids, state=s.state)
                return mapped.facts, None, q, mapped.reading
            if q.id == "glucose_value":
                mapped = map_answer(q, shown, [], other_text=text, state=s.state)
                if mapped.reading.action != "unreadable":
                    return [], None, q, mapped.reading
                # not a reading: it may still say something clinical ("he passed out")
                return [], text, q, None
            return [], text, q, None
        return [], text, None, None

    @staticmethod
    def _asked_variables(s: Session, q) -> List[str]:
        if q.kind != "multi":
            return list(q.affects)
        shown = s.pending.shown_option_ids if s.pending and s.pending.question_id == q.id else []
        return [o.var for o in q.options if o.var and o.id in shown] or [o.var for o in q.options if o.var]

    @staticmethod
    def _describe_input(s: Session, inp: UserInput) -> str:
        if inp.option_ids and s.pending:
            q = QUESTIONS_BY_ID.get(s.pending.question_id)
            if q:
                labels = [q.option(o).label for o in inp.option_ids if q.option(o)]
                msg = ", ".join(labels)
                if inp.other_text:
                    msg += f": {inp.other_text}"
                return msg
        return inp.text or inp.other_text or ""
