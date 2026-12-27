"""`Reply` objects (src/shalamar/replies.py) as plug items (src/shalamar/items.py).

The platform's own sign-up and the paediatric chatbot answer with `Reply` objects, which say what a
line is (a note, a question, a choice, a result) rather than how it is sent. This turns them into
items the way the paediatric chatbot has always laid them out on WhatsApp, so a parent gets one
message per turn rather than five notifications in a row:

- words in a row go in one message;
- what was said just before a question with options (a heading, an instruction, "Code accepted.")
  goes in the same message as its buttons, while that stays within 1,024 characters;
- a question's picture, clip or voice note goes just before it, and an offered picture or clip
  ("Show picture") in a near-empty message with one button just under it;
- a question's options are its own ids ("yes"), which still mean the same thing if tapped long
  after; a list of children is answered by position ("1"), as the chatbot reads it;
- a result is the chatbot's own (`result`, given by the chatbot that has results);
- "understood" is internal and not sent.

Pictures and recordings are named as under media/; one that is not there is left out.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from shalamar import media
from shalamar.items import BUTTONS_BODY_MAX, BUTTONS_MAX, Item

_AID_KIND = {".mp4": "video", ".ogg": "voice"}


def _aids(out: list, reply) -> None:
    """What goes with a question, if it has it: a picture or a video clip (`image`), and the line
    read aloud (`audio`). Both come before the words: a parent sees the picture, hears the
    question, and reads it."""
    for key in ("image", "audio"):
        name = reply.data.get(key)
        if not name:
            continue
        path = media.find(name)
        if path.is_file():
            kind = next((k for suffix, k in _AID_KIND.items() if name.lower().endswith(suffix)), "image")
            out.append(Item(kind, file=path))


def to_items(
    replies: Iterable,
    *,
    result: Callable[[Any], list[Item]] | None = None,
    section: str = "",
) -> list[Item]:
    """`result` turns a result Reply into items (the chatbot's own wording); `section` heads its
    lists."""
    out: list[Item] = []
    buffer: list[str] = []
    # Where a line said in the next reply's voice note starts (`voiced_by_next`): that voice note
    # and picture go there, before its words.
    starts: int | None = None

    def aids(reply) -> None:
        nonlocal starts
        before = len(out)
        _aids(out, reply)
        if starts is not None:
            moved = out[before:]
            del out[before:]
            out[starts:starts] = moved
        starts = None

    def flush() -> None:
        if buffer:
            out.append(Item("text", "\n\n".join(buffer)))
            buffer.clear()

    for reply in replies:
        if reply.kind == "offer":
            # Show picture: its own small message. Anything waiting (a section heading) goes first on
            # its own, so the instruction can travel with the question.
            flush()
            options = [{"id": str(o["id"]), "label": o["label"]} for o in reply.data.get("options", [])]
            out.append(Item("choice", reply.text, options=options))
        elif reply.kind == "choice" or reply.data.get("options"):
            body = "\n\n".join([*buffer, reply.text])
            if buffer and len(body) <= BUTTONS_BODY_MAX:
                buffer.clear()
            else:
                flush()
                body = reply.text
            given = reply.data.get("options", [])
            aids(reply)
            named = reply.kind in ("question", "offer")
            options = []
            for i, o in enumerate(given):
                option = {"id": str(o["id"]) if named and o.get("id") else str(i + 1), "label": o["label"]}
                if o.get("description"):
                    option["description"] = o["description"]
                options.append(option)
            as_list = bool(reply.data.get("list"))
            out.append(Item("choice", body, options=options, as_list=as_list, section=section))
            buttons = len(options) <= BUTTONS_MAX and not any("description" in o for o in options) and not as_list
            offer = reply.data.get("offer")
            if offer and buttons:
                offered = [{"id": str(o["id"]), "label": o["label"]} for o in offer["options"]]
                out.append(Item("choice", offer["text"], options=offered))
        elif reply.kind == "picture":
            flush()
            aids(reply)
        elif reply.kind == "question" and reply.data.get("image"):
            flush()
            aids(reply)
            buffer.append(reply.text)
        elif reply.kind == "result":
            flush()
            out.extend(result(reply) if result else [Item("text", reply.text)])
        elif reply.kind == "understood":
            continue  # internal detail; the next question carries the thread
        elif reply.text and reply.data.get("voiced_by_next"):
            flush()
            starts = len(out)
            buffer.append(reply.text)
        elif reply.text:
            if reply.data.get("audio"):
                # A note read aloud (voice notes on): its voice note goes just before its words,
                # or before the line its voice note also says, which then shares its message.
                if starts is None:
                    flush()
                aids(reply)
            buffer.append(reply.text)

    flush()
    return out
