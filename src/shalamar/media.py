"""Where a file a family is sent is found, by name: a picture or clip ("chest_indrawing.jpg") in the
platform's media/ or a chatbot's own media folder (its description's `media`), and a recording
("audio/ur-female/chest_indrawing.ogg": its language, its voice, its key) in that language's
folders (src/shalamar/languages.py). A chatbot's own file is also found by its programme and its name
("paediatrics/chest_indrawing.jpg"), which says whose it is when two chatbots use one name.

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


def _own_folders() -> dict[str, Path]:
    from shalamar import programmes

    return {d.programme: d.media for d in programmes.declared() if d.media}


def name_of(file: Path) -> str:
    """The name `find` knows a sent file by, for the conversation staff see; "" if it is in none of
    the media folders (it was made for one message)."""
    from shalamar.paths import ROOT

    for whose, folder in (*_own_folders().items(), ("", ROOT / "media")):
        if file.resolve().is_relative_to(folder.resolve()):
            inside = file.resolve().relative_to(folder.resolve()).as_posix()
            return f"{whose}/{inside}" if whose else inside
    return ""


def find(name: str) -> Path:
    """The file for a media name, in the first folder that has it (the platform's if none does)."""
    if recording := _RECORDING.fullmatch(name):
        language, file = recording.groups()
        kept = [folder / "audio" / file for folder in languages.folders(language)]
        return next((path for path in kept if path.is_file()), kept[0])
    whose, _, rest = name.partition("/")
    if rest and (folder := _own_folders().get(whose)):
        return media_path(rest, folder)
    places = folders()
    for folder in places:
        path = media_path(name, folder)
        if path.is_file():
            return path
    return media_path(name, places[0])
