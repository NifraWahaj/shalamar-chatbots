"""Every line a family can be sent, as tools/make_audio.py reads them aloud for --every-message:
the platform's own (knowledge/platform.yaml, sign-up and the shared number's lines), the paediatric
chatbot's (its rulebook and description), and those of any other chatbot listed in CHATBOTS (its
description, and the lines of its languages/ur/lines.yaml). For each, by its English words: whose it is
(where its recording goes), and the words to speak in English and in Urdu.

- A line with a slot ("{name}") is spoken in its agreed spoken version (the owner's
  languages/<code>/spoken.yaml: "your child" in place of the name), or not at all.
- Urdu only where agreed: a line's own agreed Urdu, or its spoken version's.
- Staff-typed words (notices, doctors' messages) are never recorded: they are not here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

import yaml

from shalamar import access, plug, router, settings, signup, urdu
from shalamar.paths import ROOT

BOT = ROOT / "bots" / "paediatrics"
KNOWLEDGE = BOT / "knowledge"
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
SLOT = re.compile(r"\{[a-z_]+\}")


def _both(line: str) -> list[tuple[str, str, str | None]]:
    """A platform line sent in English and Urdu together (before a family has chosen): each part,
    spoken in its own language."""
    english, _, urdu_part = line.partition("\n")
    return [(english, english, None), *([(urdu_part, "", urdu_part)] if urdu_part else [])]


class Line(NamedTuple):
    owner: str  # "platform", or the chatbot's programme: whose languages folder its recording goes in
    english: str  # the words as the chatbot sends them (what voice.for_text matches)
    en: str  # what is spoken in English
    ur: str | None  # what is spoken in Urdu, if agreed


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


def _spoken(home: Path) -> dict[str, dict[str, dict]]:
    """The agreed spoken versions in this folder (languages/), by line, then language."""
    out: dict[str, dict[str, dict]] = {}
    for language in ("en", "ur"):
        path = home / language / "spoken.yaml"
        for line, version in (
            (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
        ).items():
            out.setdefault(line, {})[language] = version
    return out


def _line(owner: str, english: str, spoken: dict) -> Line | None:
    english = english.strip()
    if not SLOT.search(english):
        said = urdu.say(english, "ur")
        return Line(owner, english, english, said if said != english and urdu.all_agreed(english) else None)
    version = spoken.get(english)
    if not version:
        return None  # no agreed spoken version: not read aloud
    ur = version.get("ur") or {}
    return Line(owner, english, version["en"]["text"], ur.get("text") if ur.get("agreed") else None)


def homes() -> dict[str, Path]:
    """Each owner's folder of languages: the platform's, the paediatric chatbot's, and any other listed."""
    listed = plug.declared(plug.listed(settings.get().chatbots))
    return {
        "platform": ROOT / "languages",
        "paediatrics": BOT / "languages",
        **{d.programme: d.languages for d in listed if d.languages and d.programme != "paediatrics"},
    }


def _described(d: plug.Description) -> list[str]:
    """What a chatbot's description says to families."""
    return [d.menu_line, d.register_line, d.consent, d.consent_agree, d.consent_decline, d.consent_thanks,
            d.consent_declined, d.stopped_line, d.resumed_line, *(m["text"] for m in d.staff_messages)]  # fmt: skip


def _other_chatbots() -> list[tuple[str, list[str], dict]]:
    """Every other listed chatbot's lines: its description's, and every line with Urdu, agreed or not."""
    out = []
    for d in plug.declared(plug.listed(settings.get().chatbots)):
        if d.programme == "paediatrics" or not d.languages:
            continue
        path = d.languages / "ur" / "lines.yaml"
        words = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
        said = [m for m in words.get("messages") or {} if " " in m.strip()]  # a lone word is a button
        out.append((d.programme, [*_described(d), *said], _spoken(d.languages)))
    return out


def family_lines() -> list[Line]:
    """Every family line to read aloud, the platform's first, each once."""
    platform_spoken = _spoken(ROOT / "languages")
    bot_spoken = _spoken(BOT / "languages")
    words = signup.WORDS
    platform = [*words["not_registered"], *words["codes"].values(), words["language"]["retry"],
                words["language"]["switched"], words["availability"]["resumed_all"], router.NOT_AVAILABLE,
                router.MENU, router.BACK, signup.UNREADABLE_MID_CHECK]  # fmt: skip
    from shalamar_paediatrics.description import DESCRIPTION as D

    rules = yaml.safe_load((KNOWLEDGE / "imci_rules.yaml").read_text(encoding="utf-8"))
    bot = _described(D)
    bot += [s for block in FAMILY_BLOCKS for s in _strings(rules.get(block))]
    bot += list(rules["emergency"].get("extra", []))
    # A module's opening line ("If you tap a wrong answer, type 'go back'..."); its Urdu is the
    # module's own (languages/ur/lines.yaml modules), which the platform cannot find by text, so English.
    intros = [m["intro"] for m in rules.get("modules", []) if m.get("intro")]
    out: dict[str, Line] = {}
    for said in (access.SEND_CODE, access.WRONG_CODE, access.TOO_MANY_TRIES):
        if re.search(r"\n[^\n]*[\u0600-\u06ff]", said):  # written in both already
            for words_, en, ur in _both(said):
                out[words_] = Line("platform", words_, en, ur)
        else:
            platform.append(said)  # English only, its Urdu from languages/ur/lines.yaml
    for english in intros:
        out[english] = Line("paediatrics", english, english, None)
    others = _other_chatbots()
    for owner, texts, spoken in (("platform", platform, platform_spoken), ("paediatrics", bot, bot_spoken), *others):
        for text in texts:
            if text and text.strip() not in out and (line := _line(owner, text, spoken)):
                out[line.english] = line
    # A line a chatbot writes in its code, not its rulebook, is listed by its agreed spoken version.
    for owner, spoken in (("platform", platform_spoken), ("paediatrics", bot_spoken), *((o, s) for o, _, s in others)):
        for english in spoken:
            if english.strip() not in out and (line := _line(owner, english, spoken)):
                out[line.english] = line
    return list(out.values())
