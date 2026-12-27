"""
Turn the chatbots' lines into voice notes, for a parent who cannot read.

    uv run python tools/make_audio.py --every-message --piper <voice>.onnx    every line not yet recorded, or reworded
    uv run python tools/make_audio.py --every-message --list                  what that would record
    uv run python tools/make_audio.py --every-message --again --piper ...     every line again
    uv run python tools/make_audio.py --list                  the lines played by a key, and how long
    uv run python tools/make_audio.py --from recordings/      package .wav/.mp3 of those into voice notes
    uv run python tools/make_audio.py --piper <voice>.onnx    speak those with a Piper voice

The lines are the platform's own and those of each chatbot listed in CHATBOTS. An owner with a
catalogue of its lines (languages/lines.yaml, src/shalamar/lines.py) has each line read aloud as
languages/<language>/audio/<id>.ogg, listed in audio/index.yaml with the words it says; a line is
recorded again only once those words change (src/shalamar/voice.py, `to_record`). Played by a key
instead: the shared number's spoken menu, and the lines of a chatbot without a catalogue (`keyed` in
its tools/recordings.py: src/shalamar/chatbot_tools.py). Each recording is mono OGG with the Opus
codec, which is the only format WhatsApp shows as a voice note with a waveform. Anything else arrives
as a file attachment.

Two ways to get the sound itself:

- **A person reads them.** Put one file per line in a folder, named after the line's owner and key
  (platform/voice.menu.wav), and pass --from. --list writes
  keys.txt there, so whoever records knows the list and the wording.
- **A Piper voice speaks them** (--piper). Piper runs on this machine, needs no account and no
  network once the voice is downloaded, and the voices used (PIPER_VOICES below) have free licences,
  so nothing here depends on a free tier lasting. They are from huggingface.co/rhasspy/piper-voices. Piper is a
  build-time tool, not a dependency of the chatbot: it is not in pyproject.toml, and the voice
  notes it writes are what ships.

      pip install "piper-tts[alignment]"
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
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import yaml

from shalamar import urdu, voice
from shalamar.family_lines import Keyed as _Keyed
from shalamar.family_lines import family_lines, homes
from shalamar.family_lines import keyed as _keyed
from shalamar.voice import _plain

ROOT = Path(__file__).resolve().parents[1]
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
# Words the voice cannot pronounce, by how they are written: the sounds the voice speaks in their
# place, to find where the word falls, and the approved recording of the word that replaces them.
# The Urdu voice has no short English "o", so "chatbot" came out as "cheet boat". Its recording is
# the same voice with that one vowel corrected.
WORDS = ROOT / "tools" / "words"
RECORDED_WORDS = {"چیٹ بوٹ": ("cˈɛʈ bˈaːʈʰ", "chatbot.ur.wav")}
# 24 kbps mono Opus: about 4.8 KB a second, so the longest line is well inside WhatsApp's 16 MB.
BITRATE = "24k"
SOURCES = (".wav", ".mp3", ".m4a", ".flac", ".ogg")
# Roughly how fast Urdu is read aloud, for the estimate in --list.
CHARS_PER_SECOND = 12


class Keyed(_Keyed):
    """A keyed line and the destination used by the recording tool."""

    def target(self, language: str) -> Path:
        folder = homes()[self.owner] / language / "audio"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{self.key}.ogg"


def keyed(language: str = "ur") -> list[Keyed]:
    return [Keyed(*line) for line in _keyed(language)]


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
        sys.exit("piper is not installed: pip install 'piper-tts[alignment]' (see this file's docstring)")
    data = Path(piper.__file__).parent / "espeak-ng-data"
    if data.is_dir():
        # The wheel passes this directory to espeak-ng, which then reads phontab from its
        # parent. Linking the files there costs nothing and makes the first run work.
        for item in data.iterdir():
            link = data.parent.parent / item.name
            if not link.exists():
                link.symlink_to(item)
    config = model.with_suffix(model.suffix + ".json")
    return PiperVoice.load(str(model), config_path=str(config) if config.is_file() else None, include_alignments=True)


def speak(voice, text: str, out: Path) -> None:
    """One line read aloud, as a .wav for `package` to turn into a voice note. Its bold marks and
    coloured dots are not spoken."""
    text = _plain(text)
    if any(word in text for word in RECORDED_WORDS):
        _speak_with_recorded_words(voice, text, out)
        return
    with wave.open(str(out), "wb") as handle:
        voice.synthesize_wav(text, handle)


def _speak_with_recorded_words(voice, text: str, out: Path) -> None:
    """`speak`, with the approved recording of each word in RECORDED_WORDS put in its place. The
    voice still speaks the whole line, so the sentence keeps its melody; the voice's own timing of
    each sound says where the word is."""
    import numpy as np  # type: ignore[import-not-found]  # comes with Piper

    names = {word: recording for word, (_, recording) in RECORDED_WORDS.items()}
    order = [names[word] for word in re.findall("|".join(map(re.escape, names)), text)]
    for word, (sounds, _) in RECORDED_WORDS.items():
        text = text.replace(word, f"[[ {sounds}, ]]")
    rate = voice.config.sample_rate
    pieces = []
    for chunk in voice.synthesize(text, include_alignments=True):
        audio = np.array(chunk.audio_float_array)
        if chunk.phoneme_alignments is None:
            sys.exit("this voice gives no timing of its sounds: pip install 'piper-tts[alignment]'")
        sounds_at = "".join(a.phoneme for a in chunk.phoneme_alignments)
        starts = np.cumsum([0] + [a.num_samples for a in chunk.phoneme_alignments])
        spans = sorted(
            (starts[m.start()], starts[m.end()])
            for sounds, _ in RECORDED_WORDS.values()
            for m in re.finditer(re.escape(sounds + ","), sounds_at)
        )
        done, kept = 0, []
        for start, end in spans:
            start, end = _quietest(audio, start, rate), _quietest(audio, end, rate)
            word = _recording(WORDS / order.pop(0), rate)
            # As loud as the voice was for the same word, so that it does not stand out.
            word *= np.sqrt(np.mean(audio[start:end] ** 2) / np.mean(word**2))
            kept += [audio[done:start], word]
            done = end
        pieces.append(np.concatenate([*kept, audio[done:]]))
    if order:
        sys.exit(f"the voice did not speak {', '.join(order)} as expected, so nothing was recorded")
    whole = np.clip(np.concatenate(pieces), -1, 1)
    with wave.open(str(out), "wb") as handle:
        handle.setparams((1, 2, rate, 0, "NONE", ""))
        handle.writeframes((whole * 32767).astype("<i2").tobytes())


def _quietest(audio, at: int, rate: int) -> int:
    """The quietest moment within 40 ms: a cut there cannot be heard."""
    import numpy as np

    near, window = int(0.04 * rate), int(0.005 * rate)
    first = max(0, at - near)
    level = np.convolve(audio[first : at + near] ** 2, np.ones(window), "same")
    return first + int(np.argmin(level))


def _recording(path: Path, rate: int):
    import numpy as np

    with wave.open(str(path)) as handle:
        if (handle.getframerate(), handle.getnchannels(), handle.getsampwidth()) != (rate, 1, 2):
            sys.exit(f"{path.name} must be a mono 16-bit recording at {rate} Hz, like the voice")
        return np.frombuffer(handle.readframes(handle.getnframes()), "<i2") / 32768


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
                    help="every other line a family is sent (voice.to_record, family_lines.py), with audio/index.yaml")  # fmt: skip
    ap.add_argument(
        "--again", action="store_true", help="with --every-message: speak every line again, not only changed ones"
    )
    args = ap.parse_args(argv)
    if args.every_message:
        return every_message(args.piper, args.list, args.again)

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


def every_message(model: Path | None, listing: bool, again: bool = False) -> int:
    """Every other line a family is sent, read aloud with this Piper voice into its owner's folder for
    the language (the platform's, or the chatbot's). Urdu only where agreed.

    - An owner with a catalogue (src/shalamar/lines.py): each line read aloud (voice.to_record) as
      audio/<id>.ogg, listed in audio/index.yaml as `<id>: <the words it says>`. Only lines never
      recorded, or reworded since, are spoken again, unless `again`. A recording of a line no longer
      read aloud is removed.
    - Any other chatbot: its lines (src/shalamar/family_lines.py), by their English words."""
    language = PIPER_VOICES.get(model.stem, "en") if model else "en"
    catalogued = voice.to_record(language)
    todo = [one for one in catalogued if again or not one[3]]
    others = [ln for ln in family_lines() if (ln.ur if language == "ur" else ln.en)]
    print(f"{len(catalogued)} catalogue lines in {language}, {len(todo)} to record; {len(others)} other lines")
    if listing or model is None:
        for home, line_id, says, _ in todo:
            print(f"{home.relative_to(ROOT)}\t{line_id}\t{says}")
        for ln in others:
            print(f"{ln.owner}\t{ln.ur if language == 'ur' else ln.en}")
        return 0
    spoken, exe = piper_voice(model), ffmpeg()
    with tempfile.TemporaryDirectory() as scratch:
        wav = Path(scratch) / "line.wav"
        for home, line_id, says, _ in todo:
            folder = home / language / "audio"
            folder.mkdir(parents=True, exist_ok=True)
            speak(spoken, says, wav)
            package(exe, wav, folder / f"{line_id}.ogg")
        keep = {line.key for line in _keyed(language)}  # played by a key: not a catalogue line
        for home in {one[0] for one in catalogued}:
            folder = home / language / "audio"
            index = {line_id: says for where, line_id, says, _ in catalogued if where == home}
            for old in folder.glob("*.ogg"):
                if old.stem not in index and old.stem not in keep:
                    old.unlink()  # a recording of a line no longer read aloud
            path = folder / "index.yaml"
            path.write_text(yaml.safe_dump(index, allow_unicode=True, sort_keys=True, width=1000), encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
        if others:
            _every_other(spoken, exe, others, language, Path(scratch))
    print(f"voice: {model.name}. Listen before this goes anywhere near a family.")
    return 0


def _every_other(spoken, exe: str, lines: list, language: str, scratch: Path) -> None:
    """The lines of chatbots without a catalogue, each named after its English words, and listed
    by them in its audio/index.yaml (src/shalamar/voice.py, `for_text`)."""
    import hashlib

    index: dict[Path, dict] = {}
    for ln in lines:
        words = (ln.ur if language == "ur" else ln.en) or ""
        folder = homes()[ln.owner] / language / "audio"
        name = f"line.{hashlib.sha256(ln.english.encode()).hexdigest()[:12]}.ogg"
        folder.mkdir(parents=True, exist_ok=True)
        wav = scratch / "line.wav"
        speak(spoken, words, wav)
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


if __name__ == "__main__":
    raise SystemExit(main())
