"""
Turn the chatbot's Urdu lines into voice notes, for a parent who cannot read.

    uv run python tools/make_audio.py --list                  what would be made, and how long
    uv run python tools/make_audio.py --list --language en    the English lines instead
    uv run python tools/make_audio.py --from recordings/      package .wav/.mp3 into voice notes
    uv run python tools/make_audio.py --piper <voice>.onnx    speak them with a Piper voice
    uv run python tools/make_audio.py --piper <voice>.onnx --questions-only

Reads the agreed Urdu from knowledge/urdu.yaml, or the English from knowledge/imci_rules.yaml,
and writes media/audio/<language>-<voice>/<key>.ogg: mono OGG with
the Opus codec, which is the only format WhatsApp shows as a voice note with a waveform. Anything
else arrives as a file attachment. See docs/text-to-speech.md for the plan and the decisions still
open.

Two ways to get the sound itself:

- **A person reads them.** Put one file per line in a folder, named after the line's key
  (chest_indrawing.wav, and so on), and pass --from. --list writes keys.txt there, so whoever
  records knows the list and the wording. 72 fixed lines, about 6 minutes of speech.
- **A Piper voice speaks them** (--piper). Piper runs on this machine, needs no account and no
  network once the voice is downloaded, and the two Urdu voices are MIT-licensed, so nothing here
  depends on a free tier lasting. They are `ur_PK-fasih-medium` (male) and
  `ur_PK-aegis_female-medium` (female), from huggingface.co/rhasspy/piper-voices. Piper is a
  build-time tool, not a dependency of the chatbot: it is not in pyproject.toml, and the voice
  notes it writes are what ships.

      pip install piper-tts
      python -m piper.download_voices --download-dir voices ur_PK-fasih-medium

  On macOS the wheel looks for espeak-ng's data one directory above where it ships it, so the
  first run fails with "phontab: No such file or directory"; --piper links the data where it is
  looked for before loading the voice.

Only Urdu lines marked `agreed: true` are included: the chatbot never says Urdu nobody has
agreed, and it must never read aloud something it would not send. English needs no such gate -
the rulebook is the English.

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

import yaml

ROOT = Path(__file__).resolve().parents[1]
# The paediatric chatbot's rulebook, Urdu and voice notes (bots/paediatrics); the platform's own
# lines (the language question) are read from its knowledge/ and written to its media/.
BOT = ROOT / "bots" / "paediatrics"
URDU = BOT / "knowledge" / "urdu.yaml"
PLATFORM_URDU = ROOT / "knowledge" / "urdu.yaml"
RULES = BOT / "knowledge" / "imci_rules.yaml"
OUT = BOT / "media" / "audio"
PLATFORM_OUT = ROOT / "media" / "audio"
PLATFORM_KEYS = {"voice.language", "voice.menu"}
# The folder each Piper voice is written to, which is also the name VOICE takes in .env. Both
# voices are kept, so either can be switched to without regenerating anything.
# Each Piper voice, and what it is: the language it reads and whether it is the female or the
# male voice. That decides both which lines are spoken and which folder they go in, so there is
# nothing to pass but the voice. Licences, all free forever with nothing to renew:
#   ur_PK-aegis_female, ur_PK-fasih   MIT
#   en_GB-cori (high)                 public domain (LibriVox recordings)
#   en_US-joe                         CC0
# CC-BY-NC voices are deliberately not here: Shalamar is a private hospital, so non-commercial
# is the same trap as the WHO video clips.
PIPER_VOICES = {
    "ur_PK-aegis_female-medium": ("ur", "female"),
    "ur_PK-fasih-medium": ("ur", "male"),
    "en_GB-cori-high": ("en", "female"),
    "en_US-joe-medium": ("en", "male"),
}
# 24 kbps mono Opus: about 4.8 KB a second, so the longest line is well inside WhatsApp's 16 MB.
BITRATE = "24k"
SOURCES = (".wav", ".mp3", ".m4a", ".flac", ".ogg")
# The two MIT-licensed Urdu voices, for --piper. Either is free to use and to keep using.
# Roughly how fast Urdu is read aloud, for the estimate in --list.
CHARS_PER_SECOND = 12
# Lines read aloud outside the questions, by the key the chatbot plays them under: the language
# question's spoken line (Urdu only: a family who chose English can read it) and the note that the
# voice notes are on. The English is the rulebook's; the Urdu, the agreed line for that English.
NOTES = {
    "voice.language": (("language", "spoken"), ("ur",)),
    "voice.on": (("read_aloud", "on_by_default"), ("en", "ur")),
}
# The language question is the platform's (src/shalamar/signup.py), the rest the rulebook's.
PLATFORM = ROOT / "knowledge" / "platform.yaml"


def _target(out: Path, key: str) -> Path:
    """Where a recording goes: the platform's own lines in its media/, the chatbot's in its own."""
    if key in PLATFORM_KEYS:
        (PLATFORM_OUT / out.name).mkdir(parents=True, exist_ok=True)
        return PLATFORM_OUT / out.name / f"{key}.ogg"
    return out / f"{key}.ogg"


def notes(language: str) -> dict[str, str]:
    """The NOTES lines in this language: Urdu only where agreed, like everything else."""
    book = {
        **yaml.safe_load(RULES.read_text(encoding="utf-8")),
        **yaml.safe_load(PLATFORM.read_text(encoding="utf-8")),
    }
    said = (
        {
            **(yaml.safe_load(URDU.read_text(encoding="utf-8")).get("messages") or {}),
            **(yaml.safe_load(PLATFORM_URDU.read_text(encoding="utf-8")).get("messages") or {}),
        }
        if language == "ur"
        else {}
    )
    out = {}
    for key, ((block, line), languages) in NOTES.items():
        english = (book.get(block) or {}).get(line)
        if language not in languages or not english:
            continue
        if language == "en":
            out[key] = english
        elif isinstance(node := said.get(english), dict) and node.get("agreed"):
            out[key] = node["text"]
    if language == "ur":
        # The shared number's menu (src/shalamar/router.py), shown only with two chatbots or more,
        # once all of its Urdu is agreed.
        from shalamar import programmes
        from shalamar.router import spoken_menu

        described = programmes.described()
        if len(described) > 1 and (menu := spoken_menu(described)):
            out["voice.menu"] = menu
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


def english_lines(questions_only: bool) -> dict[str, str]:
    """Every English line that should be read aloud, from the rulebook itself.

    The English is the rulebook, so there is no `agreed` flag to respect here: these are the
    words the chatbot already sends. Like the Urdu, not one of them carries a child's name.
    """
    book = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for sign, spec in (book.get("signs") or {}).items():
        for part in ("question", "instruction", "retry"):
            if isinstance(spec.get(part), str):
                out[sign if part == "question" else f"{sign}.{part}"] = " ".join(spec[part].split())
    for module in book.get("modules") or []:
        if module.get("intro"):
            out[f"module.{module['id']}"] = " ".join(module["intro"].split())
    for label in ("Yes", "No", "Not sure"):
        out[f"button.{label.lower()}"] = label
    return {**out, **notes("en")}


def lines(questions_only: bool, language: str = "ur") -> dict[str, str]:
    """Every line that should be read aloud, keyed by the name its file takes.

    Questions, their instructions and retries, and the buttons, are fixed strings: they can be
    recorded once and played unchanged. The results and reminders are not, because 99 of them
    carry the child's name or another value that changes (docs/text-to-speech.md), so they are
    left out unless asked for and are a later phase.
    """
    if language == "en":
        return english_lines(questions_only)
    book = yaml.safe_load(URDU.read_text(encoding="utf-8"))
    out: dict[str, str] = {}

    def agreed(node: object) -> str | None:
        if isinstance(node, dict) and isinstance(node.get("text"), str) and node.get("agreed"):
            return node["text"]
        return None

    for sign, parts in (book.get("signs") or {}).items():
        for part, node in (parts or {}).items():
            text = agreed(node)
            if text:
                out[sign if part == "question" else f"{sign}.{part}"] = text
    for name, node in (book.get("buttons") or {}).items():
        text = agreed(node)
        if text:
            out[f"button.{name}"] = text
    for name, node in (book.get("modules") or {}).items():
        text = agreed(node)
        if text:
            out[f"module.{name}"] = text
    out.update(notes("ur"))
    if not questions_only:
        for i, (_english, node) in enumerate(sorted((book.get("messages") or {}).items())):
            text = agreed(node)
            if text:
                # Keyed by position, since the English sentence is not a filename.
                out[f"message.{i:03d}"] = text
    return out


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
    ap.add_argument("--as", dest="folder", help="the folder under media/audio to write to (default: from the voice)")
    ap.add_argument("--list", action="store_true", help="list the lines and write keys.txt, make nothing")
    ap.add_argument("--questions-only", action="store_true", help="skip the results and reminders")
    ap.add_argument("--every-message", action="store_true",
                    help="every other line a family is sent (tools/family_lines.py), with audio/lines.yaml")  # fmt: skip
    args = ap.parse_args(argv)
    if args.every_message:
        return every_message(args.piper, args.list)

    language = PIPER_VOICES.get(args.piper.stem, (args.language, ""))[0] if args.piper else args.language
    want = lines(args.questions_only, language)
    chars = sum(len(t) for t in want.values())
    print(f"{len(want)} lines, {chars} characters, about {chars / CHARS_PER_SECOND / 60:.1f} minutes")

    if args.piper and not args.list:
        if not args.piper.is_file():
            sys.exit(f"no such voice: {args.piper}")
        known = PIPER_VOICES.get(args.piper.stem)
        folder = args.folder or (f"{known[0]}-{known[1]}" if known else None)
        if not folder:
            sys.exit(f"name the folder with --as: {args.piper.stem} is not one of {', '.join(PIPER_VOICES)}")
        out, voice = OUT / folder, piper_voice(args.piper)
        exe = ffmpeg()
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as scratch:
            for key, text in want.items():
                spoken = Path(scratch) / f"{key}.wav"
                speak(voice, text, spoken)
                package(exe, spoken, _target(out, key))
        size = sum(p.stat().st_size for p in out.glob("*.ogg"))
        print(f"spoke {len(want)} lines into {out.relative_to(ROOT)}, {size / 1024 / 1024:.1f} MB in all")
        print(f"voice: {args.piper.name}. Listen before this goes anywhere near a family.")
        return 0

    if args.list or not args.source:
        body = "\n".join(f"{key}\t{text}" for key, text in want.items())
        if args.source:  # a folder to record into: leave the list in it
            args.source.mkdir(parents=True, exist_ok=True)
            listing = args.source / "keys.txt"
            listing.write_text(body + "\n", encoding="utf-8")
            print(f"wrote {listing}: one line per recording, as <key><tab><what to say>")
        else:  # no folder named: print it, rather than dropping a file in the working directory
            print(body)
            print("\npass --from <folder> to write this as keys.txt and package the recordings")
        return 0

    if not args.source.is_dir():
        sys.exit(f"no such folder: {args.source}")
    exe = ffmpeg()
    out = OUT / (args.folder or f"{language}-recorded")
    out.mkdir(parents=True, exist_ok=True)
    made, missing = 0, []
    for key in want:
        found = next((p for s in SOURCES if (p := args.source / f"{key}{s}").is_file()), None)
        if found is None:
            missing.append(key)
            continue
        package(exe, found, _target(out, key))
        made += 1
    size = sum(p.stat().st_size for p in out.glob("*.ogg"))
    print(f"made {made} voice notes in {out.relative_to(ROOT)}, {size / 1024 / 1024:.1f} MB in all")
    if missing:
        print(f"no recording for {len(missing)}: {', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}")
    return 0


def every_message(model: Path | None, listing: bool) -> int:
    """Every line a family is sent besides the questions, read aloud with this Piper voice into its
    owner's media folder (the platform's, or the chatbot's), and listed by its English words in
    that folder's audio/lines.yaml, which is how the platform finds a message's recordings
    (src/shalamar/voice.py, `for_text`). Urdu only where agreed; a line with a slot only in its
    agreed spoken version (knowledge/spoken.yaml)."""
    import hashlib

    sys.path.insert(0, str(Path(__file__).parent))
    from family_lines import family_lines
    from shalamar import urdu

    language = PIPER_VOICES.get(model.stem, ("en", ""))[0] if model else "en"
    lines = [ln for ln in family_lines() if (ln.ur if language == "ur" else ln.en)]
    print(f"{len(lines)} lines in {language}")
    if listing or model is None:
        for ln in lines:
            print(f"{ln.owner}\t{ln.ur if language == 'ur' else ln.en}")
        return 0
    voice, exe, folder = piper_voice(model), ffmpeg(), f"{language}-female"
    index: dict[Path, dict] = {}
    with tempfile.TemporaryDirectory() as scratch:
        for ln in lines:
            words = (ln.ur if language == "ur" else ln.en) or ""
            root = PLATFORM_OUT if ln.owner == "platform" else OUT
            name = f"line.{hashlib.sha256(ln.english.encode()).hexdigest()[:12]}.ogg"
            (root / folder).mkdir(parents=True, exist_ok=True)
            wav = Path(scratch) / "line.wav"
            speak(voice, words, wav)
            package(exe, wav, root / folder / name)
            # What the recording says: the agreed spoken version, never the template with its slots.
            entry = {"file": f"{folder}/{name}", "says": words}
            if language != "en":
                # The agreed text it was made against: how the platform finds it in a message already
                # in that language, and knows it is stale if the text is reworded (src/shalamar/voice.py).
                entry["text"] = urdu.template(ln.english, language)
            index.setdefault(root, {}).setdefault(language, {})[ln.english] = entry
    for root, made in index.items():
        path = root / "lines.yaml"
        known = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
        known[language] = made[language]  # exactly the lines made now: a retired line is not read aloud
        listed = {Path(e["file"]).name for e in made[language].values()}
        for old in (root / folder).glob("line.*.ogg"):
            if old.name not in listed:
                old.unlink()  # a recording of words no longer sent
        path.write_text(yaml.safe_dump(known, allow_unicode=True, sort_keys=True, width=1000), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    print(f"voice: {model.name}. Listen before this goes anywhere near a family.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
