"""Where a visual aid's file is found.

A name may be a bare filename ("chest_indrawing.jpg") or a path inside media/
("audio/ur-female/chest_indrawing.ogg", one folder per language and voice, since there are
four sets of the same keys). Anything that would climb out of media/ - "..", or an absolute
path - keeps only its last part, so a name that reaches here from a request can never name a
file elsewhere on the machine.
"""

from pathlib import Path


def media_path(name: str, folder: Path) -> Path:
    """The file for a media name, always inside folder."""
    wanted = Path(name)
    outside = (
        wanted.is_absolute() or ".." in wanted.parts or not (folder / wanted).resolve().is_relative_to(folder.resolve())
    )
    if outside:
        wanted = Path(wanted.name)
    return folder / wanted
