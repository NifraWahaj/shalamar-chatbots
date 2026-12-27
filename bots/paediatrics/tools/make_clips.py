"""
Make the spoken copies of each question's clip: media/<clip>-en.mp4 and media/<clip>-ur.mp4.

    uv run python bots/paediatrics/tools/make_clips.py           every clip whose voice note changed
    uv run python bots/paediatrics/tools/make_clips.py --again   every clip

A clip (`video:` on a sign in knowledge/imci_rules.yaml) is a short silent loop made from our
photograph. Its spoken copy plays that loop under the question's own voice note
(languages/<language>/audio/<question id>.ogg, tools/make_audio.py), so the clip says exactly the
words of the message, the instruction included where the question has one (`voice_first`,
src/shalamar/lines.py). Where media/sounds/<clip>.ogg exists (a real recording of stridor or
wheeze, credited in media/README.md), it plays after a short pause. Each copy lasts as long as its
sound, plus a moment of quiet.

A copy is made again only when its voice note or sound is newer than it. Needs ffmpeg on the PATH.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from shalamar import languages, voice
from shalamar_paediatrics.paths import LANGUAGES, MEDIA
from shalamar_paediatrics.rules.engine import rulebook

SOUNDS = MEDIA / "sounds"
PAUSE = 0.7  # seconds between the words and a recorded sound
AFTER = 0.8  # seconds of the loop after the last sound


def clips() -> dict[str, str]:
    """Each clip, by its file name, and the id of the question it goes with."""
    out: dict[str, str] = {}
    for spec in rulebook()["signs"].values():
        if spec.get("video"):
            out.setdefault(spec["video"], spec["question"].id)
    return out


def make(exe: str, clip: Path, narration: Path, sound: Path | None, out: Path) -> None:
    inputs = ["-stream_loop", "-1", "-i", str(clip), "-i", str(narration)]
    words = f"[1:a]aresample=48000,aformat=channel_layouts=mono,apad=pad_dur={PAUSE if sound else AFTER}[w]"
    if sound:
        inputs += ["-i", str(sound)]
        audio = f"{words};[2:a]aresample=48000,aformat=channel_layouts=mono,apad=pad_dur={AFTER}[s];[w][s]concat=n=2:v=0:a=1[a]"
    else:
        audio = words.replace("[w]", "[a]")
    subprocess.run(
        [exe, "-y", "-loglevel", "error", *inputs, "-filter_complex", audio, "-map", "0:v", "-map", "[a]",
         "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", "-ac", "1",
         "-movflags", "+faststart", str(out)],
        check=True,
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--again", action="store_true", help="make every copy again")
    args = ap.parse_args(argv)
    exe = shutil.which("ffmpeg") or sys.exit("ffmpeg not found")
    made, skipped = 0, []
    for name, question in clips().items():
        clip = MEDIA / name
        for language in languages.codes():
            narration = LANGUAGES / language / "audio" / f"{question}.ogg"
            if not voice.recording(question, language):
                skipped.append(f"{name} ({language}): {question} has no current voice note")
                continue
            recorded = SOUNDS / f"{clip.stem}.ogg"
            sound = recorded if recorded.is_file() else None
            out = MEDIA / f"{clip.stem}-{language}.mp4"
            newest = max(p.stat().st_mtime for p in (narration, clip, *([sound] if sound else [])))
            if not args.again and out.is_file() and out.stat().st_mtime >= newest:
                continue
            make(exe, clip, narration, sound, out)
            made += 1
    print(f"made {made} spoken clips")
    for line in skipped:
        print(f"not made: {line}")
    return 1 if skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
