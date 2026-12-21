"""The adapter between the platform and the diabetes chatbot (`triage_bot`, kept exactly as supplied).

This is the only module that imports `triage_bot`. It uses one part of it, the `Orchestrator`
(one patient turn in, one reply out), and none of its web server, web app or WhatsApp sending:
the platform owns every web route and sends every message.

What the adapter fixes, whatever the environment says:
- sessions are kept in a SQLite file the platform names (without one the chatbot keeps them in
  memory and loses them on a restart);
- the optional text reader that calls an external language model is switched off, so a
  patient's words never leave the server;
- the reply is turned into plain outgoing items in the order the chatbot's own WhatsApp code
  sends them: each message, then its Urdu voice note; the glucometer video when asked for;
  then the question as numbered text, then its voice note.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from triage_bot import help_video
from triage_bot.db.store import SqliteSessionStore
from triage_bot.nlu.extractor import HybridExtractor
from triage_bot.nlu.llm import LLMExtractor
from triage_bot.orchestrator import Orchestrator, UserInput
from triage_bot.responses.renderer import question_as_text
from triage_bot.speech.audio import VoiceStore, default_store

DB_FILE = "diabetes.db"


@dataclass(frozen=True)
class Outgoing:
    """One message to send, in order. `file` is set for a voice note (.ogg) or the video (.mp4)."""

    kind: Literal["text", "voice", "video"]
    text: str = ""
    file: Path | None = None


def _reader_off() -> HybridExtractor:
    llm = LLMExtractor(api_key="", transport=None)
    llm.transport = None  # an OPENAI_API_KEY in the environment must not switch it back on
    return HybridExtractor(llm=llm)


class DiabetesBot:
    def __init__(self, data_dir: Path, *, voice: VoiceStore | bool | None = True) -> None:
        """`data_dir` holds the chatbot's own database file. `voice`: True for the bundled Urdu voice
        notes, False for none, or a VoiceStore of one's own (tests)."""
        data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = data_dir / DB_FILE
        self.voice: VoiceStore | None = default_store() if voice is True else (voice or None)
        self._bot = Orchestrator(
            store=SqliteSessionStore(str(self.db_path), channel="whatsapp"),
            nlu=_reader_off(),
            voice=self.voice,
        )

    def handle(
        self,
        patient: str,
        text: str | None = None,
        *,
        reply_id: str | None = None,
        message_id: str | None = None,
    ) -> list[Outgoing]:
        """One message from a patient: what they wrote, or the id of a button they tapped."""
        return self._outgoing(self._bot.handle(patient, self._input(text, reply_id, message_id)))

    def open(self, patient: str) -> list[Outgoing]:
        """Called when the patient picks this chatbot from the menu: an unfinished check carries on
        (its open question is asked again), and a finished one, or none, starts a new check."""
        session = self._bot.store.get(patient)
        if session is not None and self.finished(patient):
            return self.handle(patient, "new check")
        return self.handle(patient, "")

    def finished(self, patient: str) -> bool:
        """Whether this patient's check has reached its outcome and asks nothing more."""
        session = self._bot.store.get(patient)
        return session is not None and session.last_decision is not None and session.pending is None

    @staticmethod
    def _input(text: str | None, reply_id: str | None, message_id: str | None) -> UserInput:
        # A tapped option arrives as "<question id>:<option id>", as the chatbot's own WhatsApp code reads it.
        if reply_id and ":" in reply_id:
            question, option = reply_id.split(":", 1)
            return UserInput(question_id=question, option_ids=[option], message_id=message_id)
        return UserInput(text=text or "", message_id=message_id)

    def _outgoing(self, reply: dict) -> list[Outgoing]:
        items: list[Outgoing] = []
        audio = reply.get("audio") or []
        for i, message in enumerate(reply.get("messages", [])):
            items.append(Outgoing("text", message))
            self._voice(items, audio[i] if i < len(audio) else None)
        video = reply.get("video")
        if video and (path := help_video.path(video["file"])):
            items.append(Outgoing("video", video["wa_caption"], path))
        if reply.get("question"):
            items.append(Outgoing("text", question_as_text(reply["question"])))
            self._voice(items, reply.get("question_audio"))
        return items

    def _voice(self, items: list[Outgoing], note: dict | None) -> None:
        if note and note.get("id") and self.voice is not None and (path := self.voice.path(note["id"], "ogg")):
            items.append(Outgoing("voice", note.get("text", ""), path))
