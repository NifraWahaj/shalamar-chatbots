"""
The Maaboli dataset - Bimal (knowledge/maaboli_phrases.yaml): phrases families use for a child's symptoms.

    in_dataset(text)   whether the message holds one of its phrases
    emergency(text)    the part of the message that holds one of its danger phrases, or None

A message that holds a phrase is understood as being about the child's health (reading/symptoms.py,
`about_health`). A phrase of its `danger` group is an Emergency (conversation/steps/emergency.py), read with
the platform's own "no" and "long ago" words, except those the file lists as not yet one. It never answers a
question. The dataset is a draft that no native speaker or clinician has reviewed yet.
"""

from __future__ import annotations

import re
from functools import cache

import yaml

from shalamar import danger
from shalamar_paediatrics.paths import KNOWLEDGE

PATH = KNOWLEDGE / "maaboli_phrases.yaml"
# A phrase shorter than this would be found inside ordinary sentences, so it is not looked for.
SHORTEST = 4
_NOT_WORDS = re.compile(r"[^\w\s]|_")


def _plain(text: str) -> str:
    """Lower-case, punctuation as spaces, one space between words."""
    return " ".join(_NOT_WORDS.sub(" ", (text or "").lower()).split())


@cache
def _pattern() -> re.Pattern[str] | None:
    """The phrases as one pattern of whole words, longest first."""
    if not PATH.is_file():
        return None
    items = yaml.safe_load(PATH.read_text(encoding="utf-8")).get("phrases") or []
    plain = {_plain(str(item["phrase"])) for item in items}
    words = "|".join(re.escape(p) for p in sorted(plain, key=len, reverse=True) if len(p) >= SHORTEST)
    return re.compile(rf"(?<!\w)(?:{words})(?!\w)") if words else None


def in_dataset(text: str) -> bool:
    """Whether the message holds a phrase of the dataset, as whole words."""
    pattern = _pattern()
    return bool(pattern and pattern.search(_plain(text)))


@cache
def _danger() -> tuple[str, ...]:
    """Its danger phrases that are an Emergency: the `danger` group, less `emergency_not_yet`."""
    if not PATH.is_file():
        return ()
    listed = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    held = set(listed.get("emergency_not_yet") or [])
    return tuple(
        str(item["phrase"])
        for item in listed.get("phrases") or []
        if item.get("group") == "danger" and item["id"] not in held and len(_plain(str(item["phrase"]))) >= SHORTEST
    )


def emergency(text: str) -> str | None:
    """The part of the message that holds a danger phrase of the dataset, as the family wrote it, or None:
    not one that is denied close by or long past (shalamar.danger)."""
    return danger.phrase_of(text, _danger())
