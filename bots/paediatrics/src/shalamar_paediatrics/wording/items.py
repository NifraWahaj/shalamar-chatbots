"""The paediatric chatbot's replies as plug items (src/shalamar/items.py): its own layout and its
result wording."""

from __future__ import annotations

from typing import Any

from shalamar.items import Item
from shalamar.replies import Reply
from shalamar.reply_items import to_items

SECTION = "Children"  # the heading above its lists (a family's children)


def items(replies: list[Reply]) -> list[Item]:
    """What the paediatric chatbot (or sign-up, with its hooks) said, as items."""
    return to_items(replies, result=result_items, section=SECTION)


def result_items(reply: Reply) -> list[Item]:
    """A result, and the map pin to Shalamar when it has one. The pin carries the address and opens
    the map, so those two lines leave the words."""
    place = reply.data.get("location")
    text = result_text(reply.data)
    if not place:
        return [Item("text", text)]
    text = "\n".join(ln for ln in text.split("\n") if place["address"] not in ln and not ln.startswith("https://"))
    return [
        Item("text", text),
        Item("location", place={k: place[k] for k in ("latitude", "longitude", "name", "address")}),
    ]


def _bold(text: str) -> str:
    """In bold, as WhatsApp shows it; nothing for nothing."""
    return f"*{text.strip()}*" if text and text.strip() else text


def result_text(data: dict[str, Any]) -> str:
    header, action = data["header"], data["action"]

    # The header and the action often say the same thing now that both
    # name Shalamar. Do not say it twice.
    # The recommendation and the section headings in bold (*...* in WhatsApp), so the one
    # line that matters stands out in a long message.
    if data.get("footer"):
        return _agreed_result_text(data)
    lines = [_bold(header)] if action.lower().startswith(header.lower()) else [_bold(header), "", action]
    if data.get("cautious"):
        lines += ["", "Some questions could not be answered, so this advice is cautious on purpose."]

    care = data.get("home_care")
    if care and care.get("steps"):
        lines += ["", _bold(care["heading"])]
        lines += [f"- {s}" for s in care["steps"]]

    advice = data.get("advice")
    if advice and advice.get("signs"):
        lines += ["", _bold(advice["heading"])]
        lines += [f"- {s}" for s in advice["signs"]]

    follow = data.get("follow_up")
    if follow:
        lines += [""] + follow["lines"]
    return "\n".join(lines)


def _section(heading: str, items: list[str]) -> list[str]:
    """A heading and its items; one item goes on the heading's own line ("*Why:* ...")."""
    if len(items) == 1:
        return [f"{heading} {items[0]}"]
    return [heading] + [f"- {s}" for s in items]


def _agreed_result_text(data: dict[str, Any]) -> str:
    """The result in the agreed order (rulebook `result`): headline, what to do, why, the steps,
    when to go to emergency at once, one timing line, the contacts, on the way, go now, and
    "This is triage, not a diagnosis."."""
    head = f"{data['emoji']} {data['header']}" if data.get("emoji") else data["header"]
    lines = [_bold(head)]
    for t in data.get("todo") or []:
        lines += [t]
    why = data.get("why")
    if why and why.get("items"):
        lines += ["", *_section(_bold(why["heading"]), why["items"])]
    if data.get("cautious"):
        lines += ["", "Some questions could not be answered, so this advice is cautious on purpose."]
    care = data.get("home_care")
    if care and care.get("steps"):
        # One step goes on the heading's own line ("*At home:* ...").
        lines += ["", *_section(_bold(care["heading"]), care["steps"])]
    advice = data.get("advice")
    if advice and advice.get("signs"):
        lines += ["", _bold(advice["heading"])] + [f"- {s}" for s in advice["signs"]]
    follow = data.get("follow_up")
    if follow and follow.get("lines"):
        # The timing line belongs with when to come: no gap between them.
        lines += ([] if advice and advice.get("signs") else [""]) + follow["lines"]
    if data.get("action"):
        lines += ["", data["action"]]
    way = data.get("on_the_way")
    if way and way.get("steps"):
        lines += ["", *_section(_bold(way["heading"]), way["steps"])]
    if data.get("go_now"):
        lines += ["", _bold(data["go_now"])]
    lines += ["", data["footer"]]
    return "\n".join(lines)
