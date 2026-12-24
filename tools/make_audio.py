"""
Turn the chatbots' lines into voice notes, for a parent who cannot read.

    uv run python tools/make_audio.py --list                  what would be made, and how long
    uv run python tools/make_audio.py --list --language en    the English lines instead
    uv run python tools/make_audio.py --from recordings/      package .wav/.mp3 into voice notes
    uv run python tools/make_audio.py --piper <voice>.onnx    speak them with a Piper voice
    uv run python tools/make_audio.py --every-message --piper <voice>.onnx    every other line families are sent

The lines are the platform's own and those of each chatbot listed in CHATBOTS. Without --every-message,
only those played by a key: the language question, the menu, and what each chatbot gives (`keyed` in its
tools/recordings.py: tools/chatbot_tools.py). Each goes in its owner's folder for the language, as
languages/<language>/audio/<key>.ogg: mono OGG with the Opus codec, which is the only format WhatsApp
shows as a voice note with a waveform. Anything else arrives as a file attachment.

Two ways to get the sound itself:

- **A person reads them.** Put one file per line in a folder, named after the line's owner and key
  (paediatrics/chest_indrawing.wav, platform/voice.language.wav), and pass --from. --list writes
  keys.txt there, so whoever records knows the list and the wording.
- **A Piper voice speaks them** (--piper). Piper runs on this machine, needs no account and no
  network once the voice is downloaded, and the voices used (PIPER_VOICES below) have free licences,
  so nothing here depends on a free tier lasting. They are from huggingface.co/rhasspy/piper-voices. Piper is a
  build-time tool, not a dependency of the chatbot: it is not in pyproject.toml, and the voice
  notes it writes are what ships.

      pip install piper-tts
      python -m piper.download_voices --download-dir voices ur_PK-aegis_female-medium

  On macOS the wheel looks for espeak-ng's data one directory above where it ships it, so the
  first run fails with "phontab: No such file or directory"; --piper links the data where it is
  looked for before loading the voice.

Only Urdu lines marked `agreed: true` are included: the chatbot never says Urdu nobody has
agreed, and it must never read aloud something it would not send. English needs no such gate: it is
what the chatbot already sends.

Needs ffmpeg on the PATH (brew install ffmpeg).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import NamedTuple

import yaml

from chatbot_tools import own
from family_lines import family_lines, homes
from shalamar import plug, programmes, settings, urdu
from shalamar.router import spoken_menu

ROOT = Path(__file__).resolve().parents[1]
PLATFORM = ROOT / "knowledge" / "platform.yaml"
PLATFORM_URDU = ROOT / "languages" / "ur" / "lines.yaml"
# The Piper voice of each language, one for the whole language. It decides both which lines are
# spoken and which folder they go in, so there is nothing to pass but the voice. Licences, free
# forever with nothing to renew:
#   ur_PK-aegis_female   MIT
#   en_GB-cori (high)    public domain (LibriVox recordings)
# CC-BY-NC voices are deliberately not here: Shalamar is a private hospital, so non-commercial
# is the same trap as the WHO video clips.
PIPER_VOICES = {
    "ur_PK-aegis_female-medium": "ur",
    "en_GB-cori-high": "en",
}
# 24 kbps mono Opus: about 4.8 KB a second, so the longest line is well inside WhatsApp's 16 MB.
BITRATE = "24k"
SOURCES = (".wav", ".mp3", ".m4a", ".flac", ".ogg")
# Roughly how fast Urdu is read aloud, for the estimate in --list.
CHARS_PER_SECOND = 12


class Keyed(NamedTuple):
    """A line whose recording is played by its key (src/shalamar/voice.py, `recording`)."""

    owner: str  # "platform", or the chatbot's programme
    key: str
    text: str

    @property
    def name(self) -> str:
        return f"{self.owner}/{self.key}"

    def target(self, language: str) -> Path:
        """Where its recording goes: its owner's folder for the language (src/shalamar/languages.py)."""
        folder = homes()[self.owner] / language / "audio"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{self.key}.ogg"


def _platform_keyed(language: str) -> dict[str, str]:
    """The language question's spoken line, and the shared number's menu (src/shalamar/router.py), shown
    only with two chatbots or more. Urdu only, where agreed: a family who chose English can read them."""
    if language != "ur":
        return {}
    out = {}
    spoken = yaml.safe_load(PLATFORM.read_text(encoding="utf-8"))["language"]["spoken"]
    said = (yaml.safe_load(PLATFORM_URDU.read_text(encoding="utf-8")).get("messages") or {}).get(spoken) or {}
    if said.get("agreed"):
        out["voice.language"] = said["text"]
    described = programmes.described()
    if len(described) > 1 and (menu := spoken_menu(described)):
        out["voice.menu"] = menu
    return out


def keyed(language: str = "ur") -> list[Keyed]:
    """Every line played by its key, the platform's first."""
    out = [Keyed("platform", key, text) for key, text in _platform_keyed(language).items()]
    for d in plug.declared(plug.listed(settings.get().chatbots)):
        more = own(d, "recordings")
        if more and hasattr(more, "keyed"):
            out += [Keyed(d.programme, key, text) for key, text in more.keyed(language).items()]
    return out


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]
    except ImportError:
        sys.exit("ffmpeg not found: brew install ffmpeg (or pip install imageio-ffmpeg)")
    return str(imageio_ffmpeg.get_ffmpeg_exe())


def piper_voice(model: Path):
    """A loaded Piper voice, with espeak-ng's data put where the macOS wheel looks for it."""
    try:
        import piper  # type: ignore[import-not-found]  # a build-time tool, not a dependency
        from piper import PiperVoice
    except ImportError:
        sys.exit("piper is not installed: pip install piper-tts (see this file's docstring)")
    data = Path(piper.__file__).parent / "espeak-ng-data"
    if data.is_dir():
        # The wheel passes this directory to espeak-ng, which then reads phontab from its
        # parent. Linking the files there costs nothing and makes the first run work.
        for item in data.iterdir():
            link = data.parent.parent / item.name
            if not link.exists():
                link.symlink_to(item)
    config = model.with_suffix(model.suffix + ".json")
    return PiperVoice.load(str(model), config_path=str(config) if config.is_file() else None)


def speak(voice, text: str, out: Path) -> None:
    """One line read aloud, as a .wav for `package` to turn into a voice note."""
    with wave.open(str(out), "wb") as handle:
        voice.synthesize_wav(text, handle)


def package(exe: str, source: Path, out: Path) -> None:
    subprocess.run(
        [exe, "-y", "-loglevel", "error", "-i", str(source),
         "-c:a", "libopus", "-b:a", BITRATE, "-ac", "1", "-application", "voip", str(out)],
        check=True,
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", type=Path, help="folder of recordings, one per line key")
    ap.add_argument("--piper", type=Path, help=f"a Piper voice (.onnx) to speak the lines: {', '.join(PIPER_VOICES)}")
    ap.add_argument("--language", default="ur", choices=("ur", "en"), help="which lines to list or package")
    ap.add_argument("--list", action="store_true", help="list the lines and write keys.txt, make nothing")
    ap.add_argument("--every-message", action="store_true",
                    help="every other line a family is sent (tools/family_lines.py), with audio/index.yaml")  # fmt: skip
    args = ap.parse_args(argv)
    if args.every_message:
        return every_message(args.piper, args.list)

    language = PIPER_VOICES.get(args.piper.stem, args.language) if args.piper else args.language
    want = keyed(language)
    chars = sum(len(line.text) for line in want)
    print(f"{len(want)} lines, {chars} characters, about {chars / CHARS_PER_SECOND / 60:.1f} minutes")

    if args.piper and not args.list:
        if not args.piper.is_file():
            sys.exit(f"no such voice: {args.piper}")
        if args.piper.stem not in PIPER_VOICES:
            sys.exit(f"{args.piper.stem} is not one of {', '.join(PIPER_VOICES)}")
        voice, exe = piper_voice(args.piper), ffmpeg()
        with tempfile.TemporaryDirectory() as scratch:
            for i, line in enumerate(want):
                spoken = Path(scratch) / f"{i}.wav"
                speak(voice, line.text, spoken)
                package(exe, spoken, line.target(language))
        print(f"spoke {len(want)} lines")
        print(f"voice: {args.piper.name}. Listen before this goes anywhere near a family.")
        return 0

    if args.list or not args.source:
        body = "\n".join(f"{line.name}\t{line.text}" for line in want)
        if args.source:  # a folder to record into: leave the list in it
            args.source.mkdir(parents=True, exist_ok=True)
            listing = args.source / "keys.txt"
            listing.write_text(body + "\n", encoding="utf-8")
            print(f"wrote {listing}: one line per recording, as <owner>/<key><tab><what to say>")
        else:  # no folder named: print it, rather than dropping a file in the working directory
            print(body)
            print("\npass --from <folder> to write this as keys.txt and package the recordings")
        return 0

    if not args.source.is_dir():
        sys.exit(f"no such folder: {args.source}")
    exe = ffmpeg()
    made, missing = 0, []
    for line in want:
        found = next((p for s in SOURCES if (p := args.source / f"{line.name}{s}").is_file()), None)
        if found is None:
            missing.append(line.name)
            continue
        package(exe, found, line.target(language))
        made += 1
    print(f"made {made} voice notes")
    if missing:
        print(f"no recording for {len(missing)}: {', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}")
    return 0


def every_message(model: Path | None, listing: bool) -> int:
    """Every line a family is sent besides the questions, read aloud with this Piper voice into its
    owner's folder for the language (the platform's, or the chatbot's), and listed by its English
    words in its audio/index.yaml, which is how the platform finds a message's recordings
    (src/shalamar/voice.py, `for_text`). Urdu only where agreed; a line with a slot only in its
    agreed spoken version (spoken.yaml there)."""
    import hashlib

    language = PIPER_VOICES.get(model.stem, "en") if model else "en"
    lines = [ln for ln in family_lines() if (ln.ur if language == "ur" else ln.en)]
    print(f"{len(lines)} lines in {language}")
    if listing or model is None:
        for ln in lines:
            print(f"{ln.owner}\t{ln.ur if language == 'ur' else ln.en}")
        return 0
    voice, exe = piper_voice(model), ffmpeg()
    index: dict[Path, dict] = {}
    with tempfile.TemporaryDirectory() as scratch:
        for ln in lines:
            words = (ln.ur if language == "ur" else ln.en) or ""
            folder = homes()[ln.owner] / language / "audio"
            name = f"line.{hashlib.sha256(ln.english.encode()).hexdigest()[:12]}.ogg"
            folder.mkdir(parents=True, exist_ok=True)
            wav = Path(scratch) / "line.wav"
            speak(voice, words, wav)
            package(exe, wav, folder / name)
            # What the recording says: the agreed spoken version, never the template with its slots.
            entry = {"file": name, "says": words}
            if language != "en":
                # The agreed text it was made against: how the platform finds it in a message already
                # in that language, and knows it is stale if the text is reworded (src/shalamar/voice.py).
                entry["text"] = urdu.template(ln.english, language)
            index.setdefault(folder, {})[ln.english] = entry
    for folder, made in index.items():
        path = folder / "index.yaml"  # exactly the lines made now: a retired line is not read aloud
        listed = {e["file"] for e in made.values()}
        for old in folder.glob("line.*.ogg"):
            if old.name not in listed:
                old.unlink()  # a recording of words no longer sent
        path.write_text(yaml.safe_dump(made, allow_unicode=True, sort_keys=True, width=1000), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    print(f"voice: {model.name}. Listen before this goes anywhere near a family.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
