"""The lines this chatbot's recordings read, for the platform's recording tool (src/shalamar/chatbot_tools.py):
those of its rulebook, and the questions, instructions and buttons it plays by key."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

BOT = Path(__file__).resolve().parents[1]
RULES = BOT / "knowledge" / "imci_rules.yaml"
URDU = BOT / "languages" / "ur" / "lines.yaml"
# The rulebook's blocks of words families are sent; within them, keys that are never sent.
FAMILY_BLOCKS = ("tiers", "return_advice", "not_covered", "home_care", "consent", "supplements", "immunisation",
                 "checkins", "result", "out_of_scope", "harm_check", "cannot_attend", "read_aloud", "child_codes",
                 "buttons", "doctor_chat", "availability", "medicine", "conversation", "picture")  # fmt: skip
SKIP_KEYS = {"source", "note", "means", "behind_source", "id", "key", "improved_if", "if_not", "visit", "not_with",
             "only_with", "words", "phrases", "whole_message", "default_times", "emoji", "already_has", "when",
             "classifications", "sign", "if_unsure", "offer", "video_offer", "schedule", "food",
             # button labels: read as buttons, never as a message
             "option", "video_option", "option_yes", "option_no", "finish", "switch", "agree", "decline",
             "dose_options", "daily_options", "side_options", "stop_options"}  # fmt: skip


def _read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _strings(node: object):
    if isinstance(node, dict):
        for k, v in node.items():
            if k not in SKIP_KEYS:
                yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)
    elif (
        isinstance(node, str)
        and re.search(r"[A-Za-z]{2}", node)
        and (" " in node.strip() or node.strip()[-1:] in ".?!:")
    ):
        yield node  # a sentence or a heading ("Noted.", "Why:"); a lone word is a label


def messages() -> list[str]:
    """Every line of the rulebook a family is sent, besides the questions."""
    rules = _read(RULES)
    return [
        *(s for block in FAMILY_BLOCKS for s in _strings(rules.get(block))),
        *rules["emergency"].get("extra", []),
    ]


def english_only() -> list[str]:
    """Each module's opening line ("If you tap a wrong answer, type 'go back'..."): its Urdu is the
    module's own (languages/ur/lines.yaml modules), which the platform cannot find by text."""
    return [m["intro"] for m in _read(RULES).get("modules", []) if m.get("intro")]


def keyed(language: str) -> dict[str, str]:
    """Each question, instruction, retry and button, and the note that voice notes are on, by the name
    its recording takes. English is the rulebook's; Urdu only where agreed."""
    rules = _read(RULES)
    note = rules["read_aloud"]["on_by_default"]
    out: dict[str, str] = {}
    if language == "en":
        for sign, spec in (rules.get("signs") or {}).items():
            for part in ("question", "instruction", "retry"):
                if isinstance(spec.get(part), str):
                    out[sign if part == "question" else f"{sign}.{part}"] = " ".join(spec[part].split())
        for module in rules.get("modules") or []:
            if module.get("intro"):
                out[f"module.{module['id']}"] = " ".join(module["intro"].split())
        return {**out, **{f"button.{label.lower()}": label for label in ("Yes", "No", "Not sure")}, "voice.on": note}
    book = _read(URDU)
    given: dict[str, object] = {
        **{sign if part == "question" else f"{sign}.{part}": node
           for sign, parts in (book.get("signs") or {}).items() for part, node in (parts or {}).items()},
        **{f"button.{name}": node for name, node in (book.get("buttons") or {}).items()},
        **{f"module.{name}": (node or {}).get("intro") for name, node in (book.get("modules") or {}).items()},
        "voice.on": (book.get("messages") or {}).get(note),
    }  # fmt: skip
    for key, node in given.items():
        if isinstance(node, dict) and isinstance(node.get("text"), str) and node.get("agreed"):
            out[key] = node["text"]
    return out
