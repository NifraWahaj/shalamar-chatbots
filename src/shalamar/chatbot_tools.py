"""What a chatbot adds to the platform: files of its own in bots/<programme>/tools/,
beside its `languages` folder, found by name. None is needed, and nothing in the service reads them.

- `recordings.py`, only for a chatbot without a `languages/lines.yaml` catalogue, for
  src/shalamar/family_lines.py and tools/make_audio.py, each function optional:
  `messages() -> list[str]`, the lines it sends besides its description's; `english_only() -> list[str]`,
  those said in English to every family; `keyed(language) -> dict[str, str]`, the lines whose
  recording it plays by a key (`voice.recording`). A chatbot with a catalogue needs none.
- `e2e.py`, for tools/e2e_server.py: `seed(bot, store)`, its test families and conversations.
"""

from __future__ import annotations

import importlib.util
import sys
from types import ModuleType

from shalamar.plug import Description


def own(described: Description, name: str) -> ModuleType | None:
    """This chatbot's bots/<programme>/tools/<name>.py, or None if it has none."""
    path = described.languages.parent / "tools" / f"{name}.py" if described.languages else None
    if path is None or not path.is_file():
        return None
    known = f"{described.programme}_{name}"
    if known not in sys.modules or sys.modules[known].__file__ != str(path):
        spec = importlib.util.spec_from_file_location(known, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[known] = module
    return sys.modules[known]
