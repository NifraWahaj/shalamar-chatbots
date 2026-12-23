"""Where a file a family is sent is found, by name: a picture or clip ("chest_indrawing.jpg") in the
platform's media/ or a chatbot's own media folder (its description's `media`), and a recording
("audio/ur-female/chest_indrawing.ogg": its language, its voice, its key) in that language's
folders (src/shalamar/languages.py).

Anything that would climb out of media/ - "..", or an absolute
path - keeps only its last part, so a name that reaches here from a request can never name a
file elsewhere on the machine.
"""

import re
from pathlib import Path

from shalamar import languages

_RECORDING = re.compile(r"audio/([a-z]{2,3})-[a-z]+/([\w.-]+)")


def media_path(name: str, folder: Path) -> Path:
    """The file for a media name, always inside folder."""
    wanted = Path(name)
    outside = (
        wanted.is_absolute() or ".." in wanted.parts or not (folder / wanted).resolve().is_relative_to(folder.resolve())
    )
    if outside:
        wanted = Path(wanted.name)
    return folder / wanted


def folders() -> list[Path]:
    """Where media files are, in order: the platform's own, then each chatbot's."""
    from shalamar import programmes
    from shalamar.paths import ROOT

    return [ROOT / "media", *(d.media for d in programmes.declared() if d.media)]


def find(name: str) -> Path:
    """The file for a media name, in the first folder that has it (the platform's if none does)."""
    if recording := _RECORDING.fullmatch(name):
        language, file = recording.groups()
        kept = [folder / "audio" / file for folder in languages.folders(language)]
        return next((path for path in kept if path.is_file()), kept[0])
    places = folders()
    for folder in places:
        path = media_path(name, folder)
        if path.is_file():
            return path
    return media_path(name, places[0])
