"""Where the words and recordings of each language are.

One folder per language, in the platform (`languages/<code>/`) and in each chatbot (the folder its
description names as `languages`), each with, where it has any:

- `lines.yaml`: the agreed words (src/shalamar/urdu.py);
- `spoken.yaml`: what is read aloud in place of a line that changes per family (src/shalamar/family_lines.py);
- `emergencies.yaml`: the emergency words every chatbot shares, the platform's folder only
  (src/shalamar/emergencies.py);
- `audio/<key>.ogg`: the recordings, in one voice, and `audio/index.yaml`, which line each `line.*`
  recording reads (src/shalamar/voice.py).

English is written where it is said (each chatbot's rulebook and code, knowledge/platform.yaml), so
its folders have no `lines.yaml`.
"""

from pathlib import Path


def folders(language: str) -> list[Path]:
    """This language's folders, in order: the platform's own, then each chatbot's."""
    from shalamar import programmes
    from shalamar.paths import ROOT

    return [
        home / language for home in (ROOT / "languages", *(d.languages for d in programmes.declared() if d.languages))
    ]
