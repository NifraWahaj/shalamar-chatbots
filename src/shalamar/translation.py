"""
A message in the language the family chose (languages/languages.yaml), from the agreed words in
each owner's catalogue (src/shalamar/lines.py): each question, its instruction and retry, the answer
buttons, the danger signs' heading, and everything else a chatbot says (`messages`, keyed by the
English as it is said). Anything not agreed in that language is said in English.

Messages are put into the family's language as they leave for them (`localise`, `say`): a reply, a
check-in, a reminder, a staff message. A name, a number or a doctor's own words are kept as
they are. The English is matched by its words, so a line must be sent exactly as its entry reads.
"""

from __future__ import annotations

import re
from functools import cache

from shalamar import languages, lines
from shalamar.media import find as find_media

# Parts of a message that are not words for the family: ids, file names, colours.
_KEEP = {
    "id",
    "image",
    "video",
    "colour",
    "emoji",
    "by",
    "key",
    "sign",
    "value",
    "named",
    "type",
    "name",
    "code",
    "to",
    "link",
    "location",
}
_LEAD = re.compile(r"^[\s•\-*•🔴🟡🟢]*")


def _translated(language: str | None) -> bool:
    """Whether a family in this language gets anything but the English as it is written."""
    return bool(language) and language != languages.BASE and languages.known(language)


@cache
def _words(language: str) -> dict:
    """The agreed words in this language of the platform and each chatbot, read together: every line
    in one table of messages by its English, and each sign's, module's and answer button's by its id."""
    words: dict = {"messages": {}, "signs": {}, "modules": {}, "buttons": {}}
    for home in reversed(languages.homes()):  # the platform's last: its own lines are its own
        for line_id, entry in lines.catalogue(home).items():
            ready = next((w for code in languages.chain(language) if (w := lines.agreed(entry, code))), None)
            if ready is None and language not in entry:
                continue
            said = {"text": ready or entry[language], "agreed": ready is not None}
            part = line_id.split(".")
            if part[0] == "signs" and len(part) == 3:
                words["signs"].setdefault(part[1], {})[part[2]] = said
            elif part[0] == "modules" and part[-1] == "intro":
                words["modules"].setdefault(part[1], {})["intro"] = said
            elif part[0] == "answer":
                words["buttons"][entry["en"].lower()] = said
            words["messages"][entry["en"]] = said
    return words


def _agreed(entry: dict | None, drafts: bool = False) -> str | None:
    return entry["text"] if entry and (drafts or entry.get("agreed")) else None


def all_agreed(text: str, language: str) -> bool:
    """Whether every line of this English is agreed in this language: whole, or sentence by
    sentence. A line in another script already, or with no English words (a number, a link alone),
    needs nothing."""
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or _URDU_LETTER.search(line) or not re.search(r"[A-Za-z]{2}", re.sub(r"https?://\S+", "", line)):
            continue
        if _line(line, language, False) is not None:
            continue
        sentences = _SENTENCE.split(line)
        if len(sentences) > 1 and all(_line(x, language, False) is not None for x in sentences):
            continue
        return False
    return True


def template(english: str, language: str) -> str:
    """A message's words in this language as a template, its slots ("{name}") kept: the agreed text
    for exactly that English, else what `say` gives (only what is agreed; the rest in English). For
    finding a message already sent in the language (src/shalamar/voice.py)."""
    if not _translated(language):
        return english
    exact, _ = _table(language, False)
    whole = " ".join(english.split())
    for key, entry in (_words(language).get("messages") or {}).items():
        if " ".join(key.split()) == whole and (agreed := _agreed(entry)):
            return agreed
    return exact.get(whole) or say(english, language)


def sign(sign_id: str, part: str, english: str, language: str | None) -> str:
    """A sign's `question`, `instruction` or `retry`."""
    if not _translated(language):
        return english
    words = _words(language)
    # A line two signs share (the skin pinch) has one id of its own: found by its words.
    by_words = {" ".join(k.split()): v for k, v in words["messages"].items()}
    return (
        _agreed(words["signs"].get(sign_id, {}).get(part))
        or _agreed(by_words.get(" ".join(english.split())))
        or english
    )


def intro(module_id: str, english: str, language: str | None) -> str:
    if not _translated(language):
        return english
    return _agreed(_words(language).get("modules", {}).get(module_id, {}).get("intro")) or english


def units(text: str, language: str | None) -> str:
    """Numbers with their units in this language ("11 months" -> "11 مہینے"), the same words as in a
    message; for an age shown on its own line under a child's name."""
    if not _translated(language):
        return text
    return _with_units(text, str(language))


def _with_units(text: str, language: str) -> str:
    named = languages.about(language).get("units") or {}
    return re.sub(r"\b(\d+(?:\.\d+)?) (\w+)\b", lambda m: f"{m[1]} {named.get(m[2], m[2])}", text)


def button(option: dict, language: str | None) -> dict:
    """An answer button with its label in this language; its id stays the English word, so a tap
    reads the same in every language."""
    if not _translated(language):
        return option
    return {**option, "label": _agreed(_words(language).get("buttons", {}).get(option["id"])) or option["label"]}


# Placeholders filled with someone's own words (a doctor's name, the parent's words, a
# medicine as prescribed): kept as they are, and may run over a full stop.
_AS_SAID = {"by", "doctor", "quote", "word", "medicine", "code"}
# What each placeholder can hold, so that someone's own message is never taken for one of
# ours ("Ali is fine, we checked." is not "{name}, {age}."): a name has no commas, a number
# has a digit.
# ...as little as fits, so it never takes in the start of the medicine written after it.
_NUMBER = r"(?:birth|[^.!?\n]*?\d[^.!?\n]*?)"
_FILLS = {
    **dict.fromkeys(_AS_SAID, ".+?"),
    **dict.fromkeys(("name", "child", "new", "current"), r"[^,.!?\n]{1,40}?"),
    **dict.fromkeys(("days", "n", "day", "age", "time", "times", "start", "end", "due", "next", "hours"), _NUMBER),
}
_SENTENCE = re.compile(r"(?<=[.?!:])\s+(?=[A-Z\"])")


@cache
def _table(language: str, drafts: bool) -> tuple[dict, list]:
    """(exact English -> its words, [(pattern, template)] for those with {placeholders})."""
    exact, templates = {}, []
    for english, entry in (_words(language).get("messages") or {}).items():
        said = _agreed(entry, drafts)
        if not said:
            continue
        english = " ".join(english.split())  # matched as a message's words are: spaces made one
        if "{" not in english:
            exact[english] = said
            continue
        pattern, names = "", []
        for literal, name in re.findall(r"([^{]*)(?:\{(\w+)\})?", english):
            pattern += re.escape(literal)
            if name:
                fill = _FILLS.get(name, r"[^.!?\n]+?")
                pattern += f"(?P={name})" if name in names else f"(?P<{name}>{fill})"
                names.append(name)
        templates.append((re.compile(pattern + "$"), said))
    templates.sort(key=lambda t: -len(t[0].pattern))
    return exact, templates


def _runs(chunks: list[str], seps: list[str], translate, join) -> str:
    """`chunks` (with `seps` between them) translated, taking the longest run of chunks that
    `translate` knows at each point; a chunk it does not know is kept as it is."""
    out, i = "", 0
    while i < len(chunks):
        for k in range(len(chunks), i, -1):
            english = "".join(c + (seps[j] if j < k - 1 else "") for j, c in enumerate(chunks[i:k], start=i))
            if (said := translate(english)) is not None:
                break
        else:
            k, said = i + 1, chunks[i]
        out += (join(seps[i - 1]) if i else "") + said
        i = k
    return out


def _value(text: str, name: str, language: str, drafts: bool) -> str:
    """What fills a placeholder: a known phrase, a list of them ("becomes sicker or develops a
    fever"), or numbers with their units ("6 weeks and 10 weeks"). A name, or someone's own
    words, is kept."""
    if name == "medicine":
        return _medicine(text, language, drafts)
    if name in _AS_SAID:
        return text
    exact, _ = _table(language, drafts)
    joins = languages.about(language).get("joins") or {}

    def piece(p: str) -> str | None:
        if p in exact:
            return exact[p]
        if re.search(r", | or | and ", p):
            return None  # a list: each part on its own
        units = _with_units(p, language)
        return units if units != p else None  # "6 weeks", "Ali (2 years)"

    parts = re.split(r"(, | or | and )", text)
    return _runs(parts[::2], parts[1::2], piece, lambda sep: joins.get(sep, sep))


def _medicine(text: str, language: str, drafts: bool) -> str:
    """A medicine as the doctor wrote it ("Amoxicillin syrup 250 mg / 5 ml: 5 ml, 3 times a day,
    after food"): its name and dose kept, how often and when translated (src/shalamar/medicine.py)."""
    name, colon, rest = text.partition(": ")
    if not colon:
        return text
    dose, *how = rest.split(", ")
    comma = (languages.about(language).get("joins") or {}).get(", ", ", ")
    return f"{name}: " + comma.join([dose, *(_line(part, language, drafts) or part for part in how)])


def _line(text: str, language: str, drafts: bool) -> str | None:
    exact, templates = _table(language, drafts)
    if (whole := " ".join(text.split())) in exact:  # a line whose own start is a bullet or a colour
        return exact[whole]
    lead = m.group(0) if (m := _LEAD.match(text)) else ""
    body = " ".join(text[len(lead) :].split())
    if body in exact:
        return lead + exact[body]
    for pattern, said in templates:
        if found := pattern.match(body):
            return lead + said.format(**{k: _value(v, k, language, drafts) for k, v in found.groupdict().items()})
    return None


def say(text: str, language: str | None, *, drafts: bool = False) -> str:
    """One message in the language a family chose: as a whole, else paragraph by paragraph, else line
    by line, else sentence by sentence. What is not agreed in it yet stays in English."""
    if not language or not _translated(language) or not text or not text.strip():
        return text
    if (whole := _line(text, language, drafts)) is not None:
        return whole
    if "\n\n" in text:  # each paragraph whole first: a line may be agreed over several of them
        return "\n\n".join(say(part, language, drafts=drafts) for part in text.split("\n\n"))
    if "\n" in text:
        return "\n".join(say(part, language, drafts=drafts) for part in text.split("\n"))
    sentences = _SENTENCE.split(text)
    if len(sentences) < 2:
        return text
    return _runs(sentences, [" "] * (len(sentences) - 1), lambda s: _line(s, language, drafts), lambda sep: sep)


_RLM = "\u200f"
_LRM = "\u200e"
_FIRST_LETTER = re.compile(r"[A-Za-z؀-ۿ]")
# A number in parts (042-111-205-205, a range such as 2-59) inside Urdu. After an
# Urdu letter a phone takes the digits as Arabic numbers, and a hyphen or space does not join
# those, so the parts came out in reverse order: 205-205-111-042 (Unicode bidi rules W2 and W4).
# An invisible left-to-right mark just before the number makes it read as on an English phone.
# A number in one piece (1122), a time (10:30) or a decimal (37.5) shows correctly already.
_SPLIT_NUMBER = re.compile(r"(?<![\u200e0-9۰-۹+\-‐–])\+?[0-9۰-۹]+(?:[-‐–][0-9۰-۹]+)+")
_URDU_LETTER = re.compile(r"[؀-ۿ]")


def numbers_left_to_right(text: str) -> str:
    """Each number in parts in a line with Urdu in it, marked to read left to right. Lines with
    no Urdu are left as they are; a number marked already is not marked again."""
    if not text or not _URDU_LETTER.search(text):
        return text
    return "\n".join(
        _SPLIT_NUMBER.sub(lambda m: _LRM + m.group(), line) if _URDU_LETTER.search(line) else line
        for line in text.split("\n")
    )


def message_numbers(body):
    """`numbers_left_to_right` on every piece of text in a message as a channel sends it."""
    if isinstance(body, str):
        return numbers_left_to_right(body)
    if isinstance(body, list):
        return [message_numbers(v) for v in body]
    if isinstance(body, dict):
        return {k: v if k in ("id", "type", "link") else message_numbers(v) for k, v in body.items()}
    return body


def right_to_left(text: str) -> str:
    """Each right-to-left line (Arabic script, as Urdu) that starts with an English word (a child's
    name) marked right-to-left.

    A phone lays a line out by its first letter, so "Khadija کو دست لگے ہیں" came out
    left-to-right with its words in the wrong order. An invisible right-to-left mark at
    the start fixes that. Lines with no Urdu are left as they are."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith(_RLM):
            continue  # marked already: a reply can pass through here twice
        first = _FIRST_LETTER.search(line)
        if first and first.group().isascii() and re.search(r"[؀-ۿ]", line):
            lines[i] = _RLM + line
    return numbers_left_to_right("\n".join(lines))


def _data(value, language: str | None, drafts: bool, key: str = ""):
    if isinstance(value, str):
        said = say(value, language, drafts=drafts)
        # Not a button's label: WhatsApp counts every character there, up to 20.
        return said if key == "label" or not languages.right_to_left(language) else right_to_left(said)
    if isinstance(value, list):
        return [_data(v, language, drafts, key) for v in value]
    if isinstance(value, dict):
        return {k: v if k in _KEEP else _data(v, language, drafts, k) for k, v in value.items()}
    return value


def labelled(image: str, language: str | None) -> str:
    """A comparison picture with its labels in the family's language (media/<name>-ur.jpg or
    -en.jpg), else its fallback's, else in English, else the picture as it is. The Urdu one is made only once every
    label on it is agreed, so a file there is agreed. A clip goes out as it is, with no words, in
    every language (its question is read aloud by the voice note sent with it): the copy with its recorded sound
    (media/<name>-sound.mp4: stridor, wheeze) where it has one."""
    stem, dot, suffix = image.rpartition(".")
    if not dot or "/" in image:
        return image  # a path (a voice note): left as it is
    own_language = language if languages.known(language) else languages.BASE
    if suffix.lower() == "mp4":
        heard = f"{stem}-sound.mp4"
        return heard if find_media(heard).is_file() else image
    if suffix.lower() not in ("jpg", "jpeg", "png"):
        return image
    for lang in dict.fromkeys([*languages.chain(own_language or languages.BASE), languages.BASE]):
        if find_media(f"{stem}-{lang}.jpg").is_file():
            return f"{stem}-{lang}.jpg"
    return image


def localise(replies: list, language: str | None) -> list:
    """The replies for this family, changed in place (and returned): comparison pictures with
    their labels in the family's language, and the words in the language the family chose."""
    for r in replies:
        if isinstance(r.data, dict) and isinstance(r.data.get("image"), str):
            r.data["image"] = labelled(r.data["image"], language)
    if _translated(language):
        mark = right_to_left if languages.right_to_left(language) else (lambda said: said)
        for r in replies:
            r.text = mark(say(r.text, language)) if r.text else r.text
            r.data = _data(r.data, language, False)
    return replies


def language_of(store, sender_id: str) -> str | None:
    chosen = getattr(store, "family_language", None)
    return chosen(sender_id) if chosen else None


def for_family(store, sender_id: str, replies: list) -> list:
    """`localise` in the language this family chose."""
    return localise(replies, language_of(store, sender_id))


def message(body: dict, language: str | None) -> dict:
    """A message as a channel sends it (a WhatsApp body), its words in the family's language."""
    return _data(body, language, False) if _translated(language) else body


def in_every_language(text: str) -> str:
    """A message for a family who has not chosen a language yet: the English, then the same in each
    other language where all of it is agreed there, each under the last (after a blank line where the
    message has paragraphs of its own). A language that would borrow a line from its fallback is left
    out: the family has just read that line. A message already written in several stays as it is."""
    out = [text]
    same = set(text.split("\n"))  # a number or a link alone, the same in all of them
    for language in languages.others():
        said = say(text, language)
        read = {line for shown in out for line in shown.split("\n")} - same
        if said not in out and not read & set(said.split("\n")) and all_agreed(text, language):
            out.append(said)
    return ("\n\n" if "\n\n" in text else "\n").join(out)
