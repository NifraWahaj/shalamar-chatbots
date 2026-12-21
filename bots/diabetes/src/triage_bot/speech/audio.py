"""Urdu voice notes: Piper synthesis, a sentence cache, and OGG/Opus files.

Pipeline for one voice note
  Urdu script --normalize.to_speech--> spoken text --normalize.segments--> sentences
  each sentence: cached audio segment (rendered once by Piper, Opus 48 kbps)
  segments + short pauses --ffmpeg--> one voice note:
      <id>.ogg   Ogg container, Opus codec, mono, 48 kHz  (WhatsApp voice-note format)
      <id>.mp3   MP3 mono, for browsers that cannot play Ogg/Opus

Everything is content-addressed (sha256 of voice + text), so a sentence is
synthesised once and reused by every message that contains it, and a note is
built once and then served as a static file.

Offline by design
  - scripts/render_urdu_audio.py pre-renders every fixed question, option and
    instruction ahead of time (and the sentences of hundreds of simulated
    conversations), then writes audio/manifest.json
  - at run time, a note made only of cached sentences needs ffmpeg, not Piper
  - a sentence never seen before (e.g. a new meter reading) is synthesised on
    demand if the Piper model is installed, then cached. Without the model,
    that message simply has no voice note; the text is unaffected.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import normalize as N

_LOG = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VOICE = "ur_PK-fasih-medium"
VOICE_BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ur/ur_PK/fasih/medium/"

# Piper "length_scale": 1.0 is the voice's natural pace; slightly slower is
# easier to follow for older listeners and people hearing medical words.
LENGTH_SCALE = float(os.getenv("TRIAGE_URDU_LENGTH_SCALE", "1.1"))
SEGMENT_BITRATE = "48k"
NOTE_BITRATE = "24k"
MP3_BITRATE = "32k"
_ID = re.compile(r"^[0-9a-f]{20}$")


def default_audio_dir() -> Path:
    return Path(os.getenv("TRIAGE_URDU_AUDIO_DIR", REPO_ROOT / "audio"))


def default_model_path() -> Path:
    return Path(os.getenv("TRIAGE_PIPER_UR_MODEL", REPO_ROOT / "voices" / f"{DEFAULT_VOICE}.onnx"))


def _sha(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:20]


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is required to encode voice notes")
    return exe


def _run(args: List[str], data: Optional[bytes] = None) -> None:
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"] + args,
                       input=data, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr.decode(errors="replace")[-400:])


class PiperEngine:
    """One Piper voice, loaded on first use."""

    def __init__(self, model_path, length_scale: float = LENGTH_SCALE):
        self.model_path = Path(model_path)
        self.config_path = Path(str(self.model_path) + ".json")
        cfg_bytes = self.config_path.read_bytes()
        cfg = json.loads(cfg_bytes)
        self.sample_rate = int(cfg["audio"]["sample_rate"])
        self.espeak_voice = cfg.get("espeak", {}).get("voice")
        self.length_scale = length_scale
        self.name = self.model_path.name.replace(".onnx", "")
        # the cache key changes if the model, its config or the speaking rate change
        self.key = _sha(self.name, hashlib.sha256(cfg_bytes).hexdigest(),
                        str(self.model_path.stat().st_size), f"ls={length_scale}")[:12]
        self._voice = None
        self._lock = threading.Lock()

    def describe(self) -> dict:
        return {"name": self.name, "key": self.key, "sample_rate": self.sample_rate,
                "espeak_voice": self.espeak_voice, "length_scale": self.length_scale,
                "model_file": self.model_path.name}

    def synth(self, text: str):
        import numpy as np
        from piper import PiperVoice, SynthesisConfig
        with self._lock:
            if self._voice is None:
                self._voice = PiperVoice.load(str(self.model_path), str(self.config_path))
            cfg = SynthesisConfig(length_scale=self.length_scale, volume=0.9)
            chunks = [c.audio_float_array for c in self._voice.synthesize(text, cfg)]
        if not chunks:
            raise RuntimeError(f"Piper produced no audio for {text!r}")
        return np.concatenate(chunks).astype("float32")


def load_engine(model_path: Optional[Path] = None) -> Optional[PiperEngine]:
    """The Piper engine if the model and the piper package are installed, else None."""
    path = Path(model_path) if model_path else default_model_path()
    if not path.exists() or not Path(str(path) + ".json").exists():
        return None
    try:
        import piper  # noqa: F401
    except ImportError:
        _LOG.warning("piper-tts is not installed: Urdu audio limited to pre-rendered files")
        return None
    return PiperEngine(path)


class VoiceStore:
    """Pre-rendered and on-demand Urdu voice notes, as static files."""

    def __init__(self, root: Optional[Path] = None, engine: Optional[PiperEngine] = None):
        self.root = Path(root) if root else default_audio_dir()
        self.engine = engine
        self._lock = threading.RLock()
        self.manifest_path = self.root / "manifest.json"
        self.manifest = self._load_manifest()
        if engine is not None:
            if self.manifest.get("voice", {}).get("key") not in (None, engine.key):
                # a different voice or speaking rate: start a fresh index, keep old files untouched
                _LOG.info("Urdu voice changed (%s -> %s): cached notes not reused",
                          self.manifest["voice"].get("key"), engine.key)
                self.manifest = {"segments": {}, "notes": {}}
            self.manifest["voice"] = engine.describe()
        self.voice_key = self.manifest.get("voice", {}).get("key")

    # -- index ---------------------------------------------------------------
    def _load_manifest(self) -> dict:
        try:
            m = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            m.setdefault("segments", {})
            m.setdefault("notes", {})
            return m
        except (FileNotFoundError, ValueError):
            return {"segments": {}, "notes": {}}

    def save(self) -> None:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.manifest_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.manifest, ensure_ascii=False, indent=1, sort_keys=True),
                           encoding="utf-8")
            os.replace(tmp, self.manifest_path)

    @property
    def available(self) -> bool:
        return self.voice_key is not None

    def _seg_path(self, sid: str) -> Path:
        return self.root / "segments" / f"{sid}.ogg"

    def path(self, note_id: str, ext: str) -> Optional[Path]:
        """File for a note id ("ogg" or "mp3"), or None. Ids are validated: no path tricks."""
        if not _ID.match(note_id or "") or ext not in ("ogg", "mp3"):
            return None
        p = self.root / "notes" / f"{note_id}.{ext}"
        return p if p.exists() else None

    # -- building ----------------------------------------------------------------
    def _segment(self, text: str, allow_render: bool) -> Optional[str]:
        sid = _sha(self.voice_key, text)
        if sid in self.manifest["segments"] and self._seg_path(sid).exists():
            return sid
        if self.engine is None or not allow_render:
            return None
        audio = self.engine.synth(text)
        path = self._seg_path(sid)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.stem + ".part.ogg")
        _run(["-f", "f32le", "-ar", str(self.engine.sample_rate), "-ac", "1", "-i", "pipe:0",
              "-c:a", "libopus", "-b:a", SEGMENT_BITRATE, "-application", "voip", "-ar", "48000", "-ac", "1",
              str(tmp)], data=audio.tobytes())
        os.replace(tmp, path)
        self.manifest["segments"][sid] = {"text": text, "duration": round(len(audio) / self.engine.sample_rate, 3)}
        return sid

    def _pause(self, ms: int) -> Path:
        p = self.root / "segments" / f"pause_{ms}.ogg"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.stem + ".part.ogg")
            _run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{ms / 1000:.3f}",
                  "-c:a", "libopus", "-b:a", SEGMENT_BITRATE, "-application", "voip", str(tmp)])
            os.replace(tmp, p)
        return p

    def note(self, script: str, allow_render: bool = True) -> Optional[dict]:
        """The voice note for an Urdu script, building it if needed. None if it cannot be made."""
        if not script or not self.available:
            return None
        try:
            spoken = N.to_speech(script)
        except ValueError as e:
            _LOG.error("Urdu script not speakable, no voice note: %s", e)
            return None
        segs = N.segments(spoken)
        if not segs:
            return None
        nid = _sha(self.voice_key, *segs)
        with self._lock:
            info = self.manifest["notes"].get(nid)
            if info and self.path(nid, "ogg") and self.path(nid, "mp3"):
                return self._public(nid, info, script)
            try:
                sids = [self._segment(t, allow_render) for t in segs]
            except Exception as e:  # synthesis must never break the chat
                _LOG.error("Urdu synthesis failed: %s", e)
                return None
            if None in sids:
                return None
            try:
                duration = self._build(nid, sids, segs)
            except Exception as e:
                _LOG.error("voice note encoding failed: %s", e)
                return None
            info = {"segments": sids, "duration": duration}
            self.manifest["notes"][nid] = info
            self.save()
            return self._public(nid, info, script)

    def _build(self, nid: str, sids: List[str], segs: List[str]) -> float:
        out = self.root / "notes"
        out.mkdir(parents=True, exist_ok=True)
        lines, duration = ["ffconcat version 1.0"], 0.0
        for i, (sid, text) in enumerate(zip(sids, segs)):
            lines.append(f"file '{self._seg_path(sid).resolve()}'")
            duration += self.manifest["segments"][sid]["duration"]
            if i < len(sids) - 1:
                ms = N.pause_after(text)
                lines.append(f"file '{self._pause(ms).resolve()}'")
                duration += ms / 1000
        with tempfile.NamedTemporaryFile("w", suffix=".ffconcat", delete=False, encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            listing = f.name
        try:
            ogg, mp3 = out / f"{nid}.part.ogg", out / f"{nid}.part.mp3"
            _run(["-f", "concat", "-safe", "0", "-i", listing,
                  "-map", "0:a", "-c:a", "libopus", "-b:a", NOTE_BITRATE, "-vbr", "on", "-application", "voip",
                  "-ac", "1", "-ar", "48000", str(ogg),
                  "-map", "0:a", "-c:a", "libmp3lame", "-b:a", MP3_BITRATE, "-ac", "1", "-ar", "22050", str(mp3)])
            os.replace(ogg, out / f"{nid}.ogg")
            os.replace(mp3, out / f"{nid}.mp3")
        finally:
            os.unlink(listing)
        return round(duration, 2)

    @staticmethod
    def _public(nid: str, info: dict, script: str) -> dict:
        return {"id": nid, "url": f"/audio/{nid}.ogg", "url_mp3": f"/audio/{nid}.mp3",
                "duration": info["duration"], "mime": "audio/ogg; codecs=opus", "text": script}

    # -- replies -------------------------------------------------------------------
    def attach(self, reply: dict) -> dict:
        """Fill reply["audio"] / reply["question_audio"] with playable notes (None where not possible)."""
        reply["audio"] = [self.note(a["text"]) if a else None for a in reply.get("audio") or []]
        qa = reply.get("question_audio")
        reply["question_audio"] = self.note(qa["text"]) if qa else None
        return reply

    def prerender(self, scripts: Iterable[str], build_notes: bool = True) -> Dict[str, int]:
        """Render the sentences of every script (and, optionally, the complete notes)."""
        stats = {"scripts": 0, "ok": 0, "failed": 0}
        seg_before = len(self.manifest["segments"])
        for script in scripts:
            stats["scripts"] += 1
            if build_notes:
                ok = self.note(script) is not None
            else:
                try:
                    with self._lock:
                        ok = all(self._segment(t, True) for t in N.segments(N.to_speech(script)))
                except Exception as e:
                    _LOG.error("pre-render failed: %s", e)
                    ok = False
            stats["ok" if ok else "failed"] += 1
        self.save()
        stats["segments_new"] = len(self.manifest["segments"]) - seg_before
        stats["segments_total"] = len(self.manifest["segments"])
        stats["notes_total"] = len(self.manifest["notes"])
        return stats


_DEFAULT: Optional[VoiceStore] = None


def default_store() -> VoiceStore:
    """The app-wide store: pre-rendered files in audio/, Piper for new sentences if installed."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = VoiceStore(default_audio_dir(), load_engine())
    return _DEFAULT
