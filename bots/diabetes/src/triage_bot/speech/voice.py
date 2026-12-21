"""Which Urdu script is spoken after which message.

A voice note follows the text it belongs to, the way a person on WhatsApp
sends a text and then a voice message. Very short lines are not given a voice
note of their own:

  "lead"  ("Thank you. Now tell me what's going on.", "Thanks - I've noted
          145 mg/dL.") is spoken at the start of the NEXT voice note
  "tail"  (the closing line) is spoken at the end of the PREVIOUS voice note

so one turn produces a few complete voice notes instead of many fragments.
"""

from typing import List, Optional

from ..questions.definitions import QUESTIONS_BY_ID
from . import urdu as U


def question_script(payload: dict, clarification: bool, state, replaced: bool = False) -> Optional[str]:
    """Urdu script for a question exactly as shown: same text variant, same options in the same order."""
    q = U.QUESTIONS.get(payload["id"])
    if q is None:
        return None
    if replaced:
        text = U.CHOOSE_BELOW
    else:
        text = q["clarify"] if clarification and q.get("clarify") else q["text"]
        if "{pending_value}" in text:
            pending = state.glucose_pending or {}
            text = text.replace("{pending_value}", f"{pending.get('value', 0):g}" if pending else "یہ نمبر")
    lines = [text]
    if payload["kind"] == "glucose":
        lines.append(U.GLUCOSE_OPTIONS_HINT)
        return "\n\n".join(lines)
    if payload["kind"] == "multi" and U.MULTI_HINT not in text:
        lines.append(U.MULTI_HINT)
    labels = q["options"]
    for i, o in enumerate(payload["options"], 1):
        if o["id"] not in labels:
            return None  # never speak a list that differs from the one shown
        lines.append(U.option_line(i, labels[o["id"]]))
    return "\n".join(lines)


def lead_in(question_id: str) -> Optional[str]:
    return U.QUESTIONS.get(question_id, {}).get("lead_in")


def group(speech: List[Optional[str]], roles: List[str], question: Optional[str]):
    """Merge per-message scripts into voice notes.

    Returns (per_message, for_question): per_message[i] is the script of the
    voice note sent right after messages[i] (or None), for_question the one
    sent after the question.
    """
    out: List[Optional[str]] = [None] * len(speech)
    pending: List[str] = []
    last = None  # index of the last voice note, for "tail"
    for i, (sp, role) in enumerate(zip(speech, roles)):
        if not sp:
            continue
        if role == "lead":
            pending.append(sp)
            continue
        if role == "tail" and last is not None and not pending:
            out[last] = out[last] + "\n\n" + sp
            continue
        out[i] = "\n\n".join(pending + [sp])
        pending = []
        last = i
    if question:
        question = "\n\n".join(pending + [question])
    elif pending:
        # nothing follows: the short lines become one voice note on the last of them
        idx = max(i for i, sp in enumerate(speech) if sp)
        out[idx] = "\n\n".join(pending)
    return out, question
