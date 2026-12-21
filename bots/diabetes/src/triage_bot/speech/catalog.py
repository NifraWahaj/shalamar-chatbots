"""Every Urdu voice-note script the chatbot can send, for pre-rendering and tests.

fixed_scripts()        complete voice notes that never change: the intro, every
                       question (normal and clarification wording, with and
                       without its lead-in line), the fixed instructions, every
                       emergency message, the safety fallbacks
conversation_scripts() the voice notes of simulated conversations (random
                       answers through the real orchestrator), which covers the
                       composed decisions: decision + "also get checked" +
                       self-care + "get help sooner" in all their combinations
"""

import random
from typing import Iterator, List

from .. import config
from ..questions.definitions import QUESTIONS
from ..rules.definitions import RULES_BY_ID
from . import urdu as U

READINGS = ["62", "45", "130", "180", "220", "250", "280", "320", "350", "420", "520", "25", "8.1 mmol",
            "3.5 mmol", "HI", "LO", "700", "hello"]
FREE = ["ammi behosh ho gayi hain", "my sugar is 450 and I'm very thirsty", "how much insulin should I take?",
        "I can't swallow", "she is shaky and sweaty and passed out", "restart", "actually I vomited twice"]


def _question(q, clarify: bool, prefix: str = "") -> str:
    u = U.QUESTIONS[q.id]
    text = u["clarify"] if clarify and u.get("clarify") else u["text"]
    shown = [o for o in q.options if config.SHOW_FREE_TEXT_OPTION or o.id != "other"]
    lines = [text]
    if q.kind == "glucose":
        lines.append(U.GLUCOSE_OPTIONS_HINT)
        body = "\n\n".join(lines)
    else:
        if q.kind == "multi" and U.MULTI_HINT not in text:
            lines.append(U.MULTI_HINT)
        lines += [U.option_line(i, u["options"][o.id]) for i, o in enumerate(shown, 1)]
        body = "\n".join(lines)
    return (prefix + "\n\n" + body) if prefix else body


def fixed_scripts() -> List[str]:
    out = ["\n\n".join(U.INTRO)]
    for q in QUESTIONS:
        u = U.QUESTIONS[q.id]
        if "{pending_value}" not in u["text"]:  # the meter number is only known at run time
            out.append(_question(q, False))
        if u.get("lead_in"):
            out.append(_question(q, False, u["lead_in"]))
        if u.get("clarify"):
            out.append(_question(q, True, U.CLARIFY_PREFIX))
    out += [U.SCOPE_MEDICINES, U.UNCHANGED, U.GLUCAGON_YES, U.GLUCAGON_NO, U.CHOOSE_BELOW,
            U.NO_MATCHING_RULE + "\n\n" + U.CLOSING, U.STEPS_ALREADY_SENT + "\n\n" + U.CLOSING]
    out += list(U.SAFE_FALLBACK.values())
    emergency = [r for r in RULES_BY_ID if r in U.EMERGENCY_FRAMING]
    for r in emergency:
        for triggered in ([r], [r, "A3"]):
            for prefix in ("", U.UNCERTAIN_PREFIX + "\n\n"):
                out.append(prefix + U.emergency_text(r, triggered))
    return list(dict.fromkeys(out))


def conversation_scripts(n: int = 600, seed0: int = 0) -> Iterator[str]:
    """Voice-note scripts from n simulated conversations (texts only, nothing rendered)."""
    from ..nlu.extractor import HybridExtractor
    from ..nlu.llm import LLMExtractor
    from ..orchestrator import Orchestrator, UserInput

    orch = Orchestrator(nlu=HybridExtractor(llm=LLMExtractor(api_key="", transport=None)))
    seen = set()

    def emit(reply):
        for a in (reply.get("audio") or []) + [reply.get("question_audio")]:
            if a and a["text"] not in seen:
                seen.add(a["text"])
                yield a["text"]

    for seed in range(seed0, seed0 + n):
        rnd = random.Random(seed)
        sid = f"prerender-{seed}"
        reply = orch.handle(sid, UserInput(text="" if seed % 7 else rnd.choice(FREE)))
        yield from emit(reply)
        for _ in range(25):
            q = reply["question"]
            if not q:
                if rnd.random() < 0.3:
                    reply = orch.handle(sid, UserInput(text=rnd.choice(FREE)))
                    yield from emit(reply)
                    continue
                break
            opts = [x["id"] for x in q["options"]]
            if q["kind"] == "glucose":
                inp = (UserInput(text=rnd.choice(READINGS), question_id=q["id"]) if rnd.random() < 0.8
                       else UserInput(question_id=q["id"], option_ids=[rnd.choice(opts)]))
            elif q["kind"] == "multi":
                boxes = [x for x in opts if x not in ("none", "not_sure", "other")]
                r = rnd.random()
                ids = (["none"] if r < 0.5 else ["not_sure"] if r < 0.55 and "not_sure" in opts
                       else rnd.sample(boxes, k=min(len(boxes), rnd.choice([1, 1, 2, 3]))))
                inp = UserInput(question_id=q["id"], option_ids=ids)
            else:
                inp = UserInput(question_id=q["id"], option_ids=[rnd.choice(opts)])
            reply = orch.handle(sid, inp)
            yield from emit(reply)
