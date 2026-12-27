"""What a chatbot sends a family: plug items, the same for every chatbot, and how the platform turns
each into a WhatsApp message.

A chatbot answers with a list of items, in the order the family should get them. Each has a `kind`:

- `text`: words (`text`).
- `voice`, `video`, `image`: a file (`file`); a video or picture may have words under it (`text`).
- `choice`: words (`text`) and 1 to 10 `options`, each `{"id", "label"}` and, if wanted, a
  `"description"` (a smaller line under it in a list). Up to 3 options with no description are sent
  as buttons, otherwise as a list; `as_list` asks for the list anyway, `list_button` is the word on
  the button that opens it and `section` the heading above its rows. A tap answers with the
  option's id.
- `location`: a map pin (`place`: latitude, longitude, name, address).

Each may say the language its words are written in, or heard or seen in its file (`lang`: "en", "ur";
"zxx", the standard code for no language, for a map pin or a clip with no words). An item without
one is still sent, and logged (src/shalamar/router.py): in time every item will need it.

One that asks a question may name it (`question`: an id in the chatbot's `Description.questions`):
staff then see where the question comes from beside it. The family never sees it.

`Item` below is the shape; a chatbot may send any object with these attributes (only `kind` and
`text` are needed for text).

WhatsApp's limits (Meta's documentation, 22 Dec 2026) are kept, and words are never cut: a choice
whose words do not fit buttons is sent as a list; one that fits neither is sent as numbered text
with "Reply with the number of your answer." under it, the family's number is read back as that
option (src/shalamar/router.py), and staff are alerted. Anything that still
does not fit, or cannot be sent at all, is held back and staff are alerted; the rest still goes.
Each chatbot decides how it groups its words into messages; the platform sends them as given.

A chatbot that wants old buttons recognised gives the state its question is in (router.Bot's
optional `tap_state`): the platform puts it in front of every option's id, takes it off a tap, and
hands a tap from an earlier state to the chatbot's `stale_tap`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from shalamar import lines
from shalamar.paths import ROOT

_say = lines.lookup(ROOT / "languages")

KINDS = {"text", "voice", "video", "image", "choice", "location"}
MEDIA_KINDS = {"voice": "audio", "video": "video", "image": "image"}

# WhatsApp's limits, in characters (Meta's documentation, 22 Dec 2026).
TEXT_MAX = 4096
BUTTONS_MAX = 3
BUTTON_MAX = 20
BUTTONS_BODY_MAX = 1024
ROWS_MAX = 10
ROW_MAX = 24
DESCRIPTION_MAX = 72
LIST_BODY_MAX = 4096
LIST_BUTTON_MAX = 20
SECTION_MAX = 24
ID_MAX = 200

LIST_BUTTON = _say("choice.list_button")
# Under a choice sent as numbered text.
NUMBER_LINE = _say("choice.number_line")
PLACE_KEYS = ("latitude", "longitude", "name", "address")

# A state put in front of an option's id: eight hexadecimal characters (questions.state_token).
# Matched strictly, so an option whose own id happens to hold a full stop is never mistaken for a
# tagged one and cut in half.
_TOKEN = re.compile(r"^[0-9a-f]{8}$")


@dataclass(frozen=True)
class Item:
    kind: str
    text: str = ""
    file: Path | None = None
    options: Sequence[dict] = ()
    as_list: bool = False
    list_button: str = LIST_BUTTON
    section: str = ""
    place: dict | None = None
    lang: str = ""
    question: str = ""


def to_json(items: Sequence[object]) -> str:
    """These items to write down until they are sent (store/replies.py)."""
    names = [f.name for f in fields(Item)]
    return json.dumps([{n: value for n in names if (value := getattr(i, n, None))} for i in items], default=str)


def from_json(written: str) -> list[Item]:
    items = [Item(**given) for given in json.loads(written)]
    return [replace(i, file=Path(i.file)) if i.file else i for i in items]


@dataclass
class Sent:
    """What one item becomes: the WhatsApp messages, and, for a choice sent as numbered text, what
    each number answers ({"1": {"id", "title"}})."""

    bodies: list[dict] = field(default_factory=list)
    numbered: dict[str, dict] | None = None


# What Meta is given with a message of a kept reply, and gives back if it never arrives: this, the reply's
# number and the item's place in it (whatsapp.failed_later).
REPLY = "reply:"


def words_of(item: Any) -> str:
    """An item in words, for staff: its text, else what kind of file it is."""
    text = str(getattr(item, "text", "") or "")
    place = getattr(item, "place", None) or {}
    return text or (f"Map pin: {place.get('name', '')}" if place else f"A {_FILES.get(item.kind, 'message')}")


_FILES = {"voice": "voice note", "video": "video", "image": "picture"}


def problem(item: object) -> str | None:
    """Why this item cannot be sent at all, or None. (Words over WhatsApp's limits are not a
    problem here: `render` finds another way, or says so.)"""
    kind, text = getattr(item, "kind", None), getattr(item, "text", "")
    if kind not in KINDS:
        return f"kind {kind!r} is not one of {', '.join(sorted(KINDS))}"
    if not isinstance(text, str):
        return f"text is {type(text).__name__}, not words"
    if kind == "text" and not text.strip():
        return "a text with no words"
    if kind in MEDIA_KINDS:
        file = getattr(item, "file", None)
        if not (isinstance(file, Path) and file.is_file()):
            return f"a {'voice note' if kind == 'voice' else kind} with no file to send"
    if kind == "choice":
        options = list(getattr(item, "options", ()) or ())
        if not text.strip():
            return "a choice with no words"
        if not options:
            return "a choice with no options"
        for o in options:
            if not (isinstance(o, dict) and str(o.get("id") or "").strip() and str(o.get("label") or "").strip()):
                return f"an option without an id and a label: {o!r}"
    if kind == "location":
        place = getattr(item, "place", None)
        if not (isinstance(place, dict) and all(k in place for k in PLACE_KEYS)):
            return "a map pin without " + ", ".join(PLACE_KEYS)
    return None


def tagged(token: str, option_id: str) -> str:
    """ "<token>.<answer>", inside WhatsApp's 200 characters for an id."""
    return f"{token}.{option_id}"[:ID_MAX] if token else option_id[:ID_MAX]


def split_tap(raw: str) -> tuple[str | None, str]:
    """ "<token>.<answer>" -> (token, answer); anything else -> (None, the id as sent)."""
    token, sep, answer = raw.partition(".")
    if sep and _TOKEN.match(token):
        return token, answer
    return None, raw


def render(
    item: object,
    token: str = "",
    upload: Callable[[Path], str | None] | None = None,
    shown: Callable[[str], str] = lambda words: words,
) -> Sent | str:
    """One item as WhatsApp messages; or why it cannot be sent (a str). A picture, clip or voice
    note that does not upload is left out (an empty Sent): an aid must never cost the words.
    `shown` gives words as the family will receive them (in their language, with its marks), so the limits
    are kept as WhatsApp counts them."""
    if why := problem(item):
        return why
    kind, text = getattr(item, "kind", None), getattr(item, "text", "")
    if kind == "text":
        if len(shown(text)) > TEXT_MAX:
            return f"a text of {len(text)} characters, over WhatsApp's {TEXT_MAX}"
        return Sent([{"type": "text", "text": {"body": text}}])
    if kind in MEDIA_KINDS:
        file: Path = getattr(item, "file")  # noqa: B009 - checked by problem()
        media = upload(file) if upload else None
        if not media:
            return Sent()
        wire = MEDIA_KINDS[kind]
        body: dict = {"id": media}
        if text and kind in ("video", "image"):
            body["caption"] = text
        return Sent([{"type": wire, wire: body}])
    if kind == "location":
        place = getattr(item, "place", None) or {}
        return Sent([{"type": "location", "location": {k: place[k] for k in PLACE_KEYS}}])
    return _choice(item, token, lambda words: len(shown(words)))


def _choice(item: object, token: str, size: Callable[[str], int]) -> Sent | str:
    text = getattr(item, "text", "")
    options = [dict(o) for o in getattr(item, "options", ())]
    labels = [str(o["label"]) for o in options]
    described = any(o.get("description") for o in options)
    button = getattr(item, "list_button", LIST_BUTTON) or LIST_BUTTON
    section = getattr(item, "section", "") or ""
    rows = []
    for o in options:
        row = {"id": tagged(token, str(o["id"])), "title": str(o["label"])}
        if o.get("description"):
            row["description"] = str(o["description"])
        rows.append(row)
    if (
        len(options) <= BUTTONS_MAX
        and not described
        and not getattr(item, "as_list", False)
        and all(size(label) <= BUTTON_MAX for label in labels)
        and size(text) <= BUTTONS_BODY_MAX
    ):
        buttons = [{"type": "reply", "reply": r} for r in rows]
        return Sent(
            [
                {
                    "type": "interactive",
                    "interactive": {"type": "button", "body": {"text": text}, "action": {"buttons": buttons}},
                }
            ]
        )
    if (
        len(options) <= ROWS_MAX
        and all(size(label) <= ROW_MAX for label in labels)
        and all(size(str(o.get("description") or "")) <= DESCRIPTION_MAX for o in options)
        and size(text) <= LIST_BODY_MAX
        and size(button) <= LIST_BUTTON_MAX
        and size(section) <= SECTION_MAX
    ):
        listed: dict = {"rows": rows}
        if section:
            listed = {"title": section, "rows": rows}
        return Sent(
            [
                {
                    "type": "interactive",
                    "interactive": {
                        "type": "list",
                        "body": {"text": text},
                        "action": {"button": button, "sections": [listed]},
                    },
                }
            ]
        )
    # Fits neither: numbered text, read back by the platform.
    lines = []
    for i, o in enumerate(options, 1):
        extra = f" ({o['description']})" if o.get("description") else ""
        lines.append(f"{i}. {o['label']}{extra}")
    words = "\n\n".join([text, "\n".join(lines), NUMBER_LINE])
    if size(words) > TEXT_MAX:
        return f"a choice of {len(options)} options too long for WhatsApp even as numbered text"
    numbered = {
        str(i): {"id": r["id"], "title": str(o["label"])} for i, (r, o) in enumerate(zip(rows, options, strict=True), 1)
    }
    return Sent([{"type": "text", "text": {"body": words}}], numbered)
