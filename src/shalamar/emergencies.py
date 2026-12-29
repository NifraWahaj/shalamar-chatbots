"""The emergency words every chatbot shares, read by the platform in whatever a family types, before
sign-up, the menu or any chatbot (src/shalamar/router.py, `_emergency`), for the chatbots that are on for it.

Each language's words are in its folder: `languages/<code>/emergencies.yaml`, with

- `phrases`: found anywhere in a message, as whole words ("not breathing");
- `whole_message`: only when they are all of it ("emergency").

They are read in every language, whatever the family's own: a parent who chose English may still type
an emergency in Roman Urdu. **Every word is agreed by the project lead first.** The
first were agreed on 24 December 2026: those the Paediatrics chatbot uses.

Ordinary phrases that only look like one ("not breathing fast") are set aside (languages/danger.yaml).

It reads words, not meaning, and misses what is not listed: a safety net, never a promise.
"""

from __future__ import annotations

import re
from functools import cache

import yaml

from shalamar import danger
from shalamar.paths import ROOT

FILE = "emergencies.yaml"


def _plain(text: str) -> str:
    """Lower-case words with one space between them; apostrophes closed up ("isn't" as "isnt")."""
    closed = re.sub(r"['’‘`]", "", text.lower())
    return " ".join(re.findall(r"\w+", closed))


@cache
def words() -> tuple[frozenset[str], frozenset[str]]:
    """Every shared phrase, and every whole message, in all languages."""
    phrases: set[str] = set()
    whole: set[str] = set()
    for path in sorted((ROOT / "languages").glob(f"*/{FILE}")):
        listed = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        phrases |= {p for w in listed.get("phrases") or [] if (p := _plain(str(w)))}
        whole |= {p for w in listed.get("whole_message") or [] if (p := _plain(str(w)))}
    return frozenset(phrases), frozenset(whole)


def found(text: str | None) -> bool:
    """Whether these typed words hold a shared emergency."""
    said = _plain(text or "")
    phrases, whole = words()
    if not said:
        return False
    return said in whole or any(f" {p} " in f" {said} " and danger.still_said(text or "", p) for p in phrases)
