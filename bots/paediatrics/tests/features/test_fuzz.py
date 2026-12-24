"""
Thousands of random conversations, checked against rules that must never break.

    uv run pytest tests/features/test_fuzz.py
    FUZZ_RUNS=2000 uv run pytest tests/features/test_fuzz.py     # longer
    FUZZ_FROM=123456 FUZZ_RUNS=2000 uv run pytest ...              # new chats, from seed 123456

Hand-written tests check what someone thought of; the bugs found on the phone tests were all
two ordinary things combined (a code typed at the harm question, "urdu" at the consent, a
check-in after a doctor's chat). So this plays a registered family through the whole chatbot
with a random mix of everything a parent sends - the buttons on screen, typed yes/no in three
languages, numbers, "not sure", "go back", "start again", "urdu"/"english", "voice off", right
and wrong codes, gibberish, emergency words, photos - and after every message checks:

- nothing crashes, and the family always gets a reply;
- a danger sign answered yes or "not sure" never ends in anything but an emergency;
- a result that is not an emergency never sits on a danger sign answered yes or "not sure";
- a wrong code is never taken as an answer (the question waiting stays the same);
- the family's language only changes when they ask for it.

Each run is seeded, so a failure prints the seed and the messages that led to it, and
`FUZZ_SEED=<seed>` plays exactly that run again.
"""

from __future__ import annotations

import os
import random

from helpers import CH, e

from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.rules.questions import collect_signs
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

RUNS = int(os.environ.get("FUZZ_RUNS", "150"))
STEPS = 45
DANGER = set(collect_signs(e.derived["any_danger_sign"], e))
STAFF = {"id": "", "username": "fuzz", "name": "Fuzz"}

TYPED = [
    "yes",
    "no",
    "not sure",
    "haan",
    "nahi",
    "ji",
    "pata nahi",
    "ہاں",
    "نہیں",
    "1",
    "2",
    "3",
    "go back",
    "wapas",
    "start again",
    "hi",
    "ok",
    "theek hai",
    "fever",
    "khansi hai",
    "loose motions",
    "asdkj qwe",
    "my baby is sick",
    "45",
    "55",
    "30",
    "۳۰",
    "4 days",
    "102",
    "39",
    "0",
    "200",
    "voice off",
    "voice on",
    "I agree",
    "I don't agree",
    "Yes, read them out",
    "No, text only",
]
LANGUAGE_WORDS = ["urdu", "english", "اردو", "انگریزی"]
EMERGENCY = ["he is not breathing", "fit aa raha hai", "she is having a fit", "behosh hai"]
WRONG_CODES = ["100001", "my code is 1000 02", "999999"]


def family(tmp_path, seed: int):
    store = SQLiteStore(tmp_path / f"fuzz-{seed}.db")
    conv = Conversation(e, store, require_enrolment=True)
    phone = f"9230011{seed % 100000:05d}"
    out = registration.register(
        store, STAFF, phone, "", [{"name": "Ali", "dob": "2023-06-01"}, {"name": "Sara", "dob": "2025-09-01"}]
    )
    return store, conv, phone, [c["code"] for c in out["codes"]]


def on_screen(replies) -> list[str]:
    """What the parent could tap: the buttons of the last message that has any."""
    for reply in reversed(replies):
        options = (reply.data or {}).get("options") or []
        offer = ((reply.data or {}).get("offer") or {}).get("options") or []
        if options or offer:
            return [str(o.get("label")) for o in options + offer if o.get("label")]
    return []


def pick(rng: random.Random, replies, codes: list[str]) -> tuple[str, str]:
    """One message a parent might send next, and what kind it is."""
    buttons = on_screen(replies)
    roll = rng.random()
    if buttons and roll < 0.55:
        return "tap", rng.choice(buttons)
    if roll < 0.80:
        return "typed", rng.choice(TYPED)
    if roll < 0.86:
        return "language", rng.choice(LANGUAGE_WORDS)
    if roll < 0.91:
        return "wrong code", rng.choice(WRONG_CODES)
    if roll < 0.95:
        return "code", rng.choice(codes)
    if roll < 0.98:
        return "photo", "(photo)"
    return "emergency", rng.choice(EMERGENCY)


def play(tmp_path, seed: int) -> list[str]:
    """One random conversation. Returns the problems found (empty when all rules held)."""
    rng = random.Random(seed)  # noqa: S311 - test data, not secrets
    store, conv, phone, codes = family(tmp_path, seed)
    said: list[str] = []
    problems: list[str] = []
    replies = conv.handle(CH, phone, rng.choice(codes))
    said.append(f"code -> {[r.kind for r in replies]}")
    for _ in range(STEPS):
        kind, text = pick(rng, replies, codes)
        before = store.get_conversation(CH, phone) or {}
        language_before = store.family_language(phone)
        try:
            if kind == "photo":
                replies = conv.unreadable(CH, phone, "sent a photo", "Please type.", urgent="Call 1122.")
            else:
                replies = conv.handle(CH, phone, text)
        except Exception as exc:  # any crash is the finding
            problems.append(f"crashed on {kind} {text!r}: {exc!r}")
            break
        after = store.get_conversation(CH, phone) or {}
        said.append(f"{kind} {text!r} -> {[r.kind for r in replies]}")

        if not replies:
            problems.append(f"no reply to {kind} {text!r}")
        taken = after.get("pending") != before.get("pending") or any(r.kind == "result" for r in replies)
        if kind == "wrong code" and before.get("stage") == "asking" and before.get("pending") and taken:
            problems.append(f"wrong code {text!r} was taken as an answer to {before.get('pending')}")
        changed = language_before and store.family_language(phone) != language_before
        if kind != "language" and changed and before.get("stage") != "language":
            problems.append(f"language changed from {language_before} on {kind} {text!r}")
        for reply in replies:
            if reply.kind != "result":
                continue
            aid = before.get("assessment_id") or after.get("assessment_id")
            facts = conv.store.facts(aid) if aid else {}
            danger = sorted(s for s in DANGER if s in facts and facts[s] in (True, None))
            colour = (reply.data or {}).get("colour")
            if danger and colour != "pink":
                problems.append(f"danger sign {danger} answered yes/not sure, yet the result was {colour}")
        if problems:
            break
    if problems:
        problems.append(f"seed {seed}; the messages: " + " | ".join(said))
    return problems


def test_random_conversations_never_break_the_rules(check, tmp_path):
    fixed = os.environ.get("FUZZ_SEED")
    start = int(os.environ.get("FUZZ_FROM", "0"))
    seeds = [int(fixed)] if fixed else range(start, start + RUNS)
    found = []
    for seed in seeds:
        found += play(tmp_path, seed)
        if found:
            break
    check("every rule held in every random conversation", found, [])
