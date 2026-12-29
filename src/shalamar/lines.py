"""
Every line a family can be sent, in one catalogue per owner: the platform's
(`languages/lines.yaml`) and each chatbot's (`lines.yaml` in the folder its description names as
`languages`). One entry per line, by its id:

    signs.fever.question:
      en: "Does your child have a fever?"
      ur: "کیا آپ کے بچے کو بخار ہے؟"
      agreed: [ur]
      voice: {en: "...", ur: "..."}

- `en` is what is sent in English. Each other language of languages/languages.yaml has its words
  under its code (`ur`), said only once that code is in `agreed` (until then a family who chose it
  gets the English).
- `voice` (optional) is what the voice note says in place of the line, where the two differ: "your
  child" in place of a child's name. Each language's is agreed with the line's.
- `one_language: true` marks a line written in several languages at once, or a language's own name:
  it has no other words of its own, and its `voice` says each language's part.
- `voice_first: <id>` (optional): the voice note says that line first, then this one (a question
  and the instruction sent just before it make one voice note; the instruction has none of its own).
- `aloud` (optional) says where a line is not read aloud on its own: `false` for a button's label,
  a piece of other lines ("your child", "6 weeks") or words never sent in a chat message; a list of
  codes (`[ur]`) for a line read aloud in those languages only. Every other line has a voice note in each language.
- A rulebook or a settings file names a line with the `!line` tag (`question: !line
  signs.fever.question`); code names it with `line(folder, id)`. A chatbot names one of the
  platform's as `platform:<id>` (the hospital's address, written once). The words themselves are written
  only here.

What is read from a catalogue is a `Line`: the words in English, which also know their id.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from shalamar import languages
from shalamar.paths import ROOT

FILE = "lines.yaml"


class Line(str):
    """A line's English words, with the id of its catalogue entry."""

    id: str

    def __new__(cls, text: str, line_id: str) -> Line:
        made = super().__new__(cls, text)
        made.id = line_id
        return made

    def __reduce__(self):
        return (Line, (str(self), self.id))

    def __deepcopy__(self, memo) -> Line:
        return self


class MissingLine(KeyError):
    """A rulebook or the code names a line its catalogue does not have."""


@cache
def catalogue(folder: Path) -> dict[str, dict[str, Any]]:
    """The entries of one owner's catalogue (`<folder>/lines.yaml`), by id; empty when it has none."""
    path = Path(folder) / FILE
    if not path.is_file():
        return {}
    entries = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for line_id, entry in entries.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("en"), str):
            raise ValueError(f"{path}: {line_id} has no English (en)")
        if not isinstance(entry.get("agreed", []), list):
            raise ValueError(f"{path}: {line_id}: agreed is a list of language codes ([ur])")
    return entries


PLATFORM = "platform:"


def line(folder: Path, line_id: str) -> Line:
    """One line of this owner's catalogue, in English; `platform:<id>`, one of the platform's (the
    hospital's name and address, written once)."""
    if line_id.startswith(PLATFORM):
        folder, line_id = ROOT / "languages", line_id.removeprefix(PLATFORM)
    entry = catalogue(Path(folder)).get(line_id)
    if entry is None:
        raise MissingLine(f"{Path(folder) / FILE} has no line {line_id!r}")
    return Line(entry["en"], line_id)


def agreed(entry: dict[str, Any] | None, language: str | None) -> str | None:
    """An entry's words in this language: English always, any other only once agreed in it."""
    if not entry or not language:
        return None
    if language == "en":
        return str(entry["en"])
    words = entry.get(language)
    return str(words) if words and language in (entry.get("agreed") or []) else None


def shown(entry: dict[str, Any] | None, language: str | None) -> str | None:
    """The words a family in this language is sent: the agreed ones, or a draft in a language that
    shows its drafts (languages/languages.yaml, `show_drafts`). None: its fallback, then English."""
    if (words := agreed(entry, language)) is not None or not entry or not language:
        return words
    draft = entry.get(language)
    return str(draft) if draft and languages.shows_drafts(language) else None


def lookup(folder: Path):
    """`line` for one owner: `say = lookup(LANGUAGES)`, then `say(<id>)`."""

    def say(line_id: str) -> Line:
        return line(folder, line_id)

    return say


def load(text: str | bytes, folder: Path) -> Any:
    """A YAML file whose `!line <id>` values are lines of this owner's catalogue."""

    class _Loader(yaml.SafeLoader):
        pass

    def _line(loader: yaml.SafeLoader, node: yaml.Node) -> Line:
        return line(folder, str(loader.construct_scalar(node)))  # type: ignore[arg-type]

    _Loader.add_constructor("!line", _line)
    return yaml.load(text, Loader=_Loader)  # noqa: S506 - a SafeLoader with one more tag


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(Line, lambda dumper, value: dumper.represent_str(str(value)))


def dump(data: Any, **options: Any) -> str:
    """`yaml.safe_dump` of data read with `load`: each line written out as its English words."""
    return yaml.dump(data, Dumper=_Dumper, **options)


def used(text: str) -> set[str]:
    """The ids a YAML file names with `!line`."""
    return set(re.findall(r"!line\s+([\w.\-:]+)", text))


def pair(folder: Path, line_id: str, language: str = "ur") -> tuple[Line, str]:
    """A line in English and in another language where agreed (else English again), for what is
    shown in both at once (a printed slip)."""
    english = line(folder, line_id)
    return english, agreed(catalogue(Path(folder)).get(line_id), language) or str(english)


_NAMED_IN_CODE = re.compile(r"""\b(?:say|_say|pair|line)\(\s*(?:[^,()"']+,\s*)?["']([a-z_]+(?:\.[\w]+)+)["']""")
_QUOTED = re.compile(r"""["']([a-z_]+(?:\.[\w]+)+)["']""")


def problems(folder: Path, sources: list[Path]) -> list[str]:
    """What is wrong with one owner's catalogue, given the folders of its code and rulebooks (its
    `.py` and `.yaml` files): a line nothing names (unused), a name with no line, and two entries
    with the same words (one line, one id). Empty when there is nothing."""
    entries = catalogue(Path(folder))
    named: set[str] = set()  # by `!line` or a call, so each must exist
    mentioned: set[str] = set()  # any quoted id: a line looked up by a key built in code counts as used
    for source in sources:
        for path in sorted(Path(source).rglob("*")):
            if path.suffix not in (".py", ".yaml") or path.name == FILE or "audio" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".yaml":
                named |= used(text)
            else:
                named |= set(_NAMED_IN_CODE.findall(text))
                mentioned |= set(_QUOTED.findall(text))
    out = [f"{line_id}: not used" for line_id in entries if line_id not in named | mentioned]
    platform = catalogue(ROOT / "languages")
    out += [f"{line_id}: named, but not in {FILE}" for line_id in sorted(named - set(entries))
            if line_id.removeprefix(PLATFORM) not in platform or not line_id.startswith(PLATFORM)]  # fmt: skip
    seen: dict[tuple[str, ...], str] = {}
    for line_id, entry in entries.items():
        words = (entry["en"], *(str(v) for k, v in sorted(entry.items()) if len(k) == 2 and k != "en"))
        if words in seen:
            out.append(f"{line_id}: the same words as {seen[words]}")
        seen.setdefault(words, line_id)
    return out
