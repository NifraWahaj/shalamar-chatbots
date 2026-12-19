"""
A media name is found inside media/, and nothing outside media/ can be named.

    uv run pytest tests/features/test_media_path.py
"""

from shalamar.media import media_path


def test_media_path(check, tmp_path):
    check("a bare name", media_path("clip.mp4", tmp_path), tmp_path / "clip.mp4")
    check("only a bare name when it climbs", media_path("../x/clip.mp4", tmp_path), tmp_path / "clip.mp4")
    # A name may also be a path inside media/: the recordings are one folder per language and
    # voice (src/shalamar/voice.py).
    check(
        "a folder inside media/ is kept",
        media_path("audio/ur-female/cough.ogg", tmp_path),
        tmp_path / "audio" / "ur-female" / "cough.ogg",
    )
    # Nothing outside media/ can be named, however it is spelled.
    for climb in ("../../etc/passwd", "audio/../../etc/passwd", "/etc/passwd", "audio/ur-female/../../../x.png"):
        got = media_path(climb, tmp_path)
        check(f"{climb!r} stays inside media/", tmp_path.resolve() in got.resolve().parents, True)
