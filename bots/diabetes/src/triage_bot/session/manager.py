"""In-memory sessions (the default; db/store.py adds optional SQLite persistence).

One Session per conversation id (the WhatsApp number, or a browser chat id).
Everything is lost when the server restarts, which is fine for a prototype.
"""

import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..questions.selector import QuestionHistory
from ..state.models import PatientState


@dataclass
class PendingQuestion:
    question_id: str
    shown_option_ids: List[str]  # exactly what the patient saw (multi-select shows only unknown boxes)
    clarification: bool = False


@dataclass
class Session:
    session_id: str
    state: PatientState = field(default_factory=PatientState)
    history: QuestionHistory = field(default_factory=QuestionHistory)
    pending: Optional[PendingQuestion] = None
    last_decision: Optional[dict] = None
    turn: int = 0
    audit: List[dict] = field(default_factory=list)
    processed_ids: set = field(default_factory=set)
    leads_shown: set = field(default_factory=set)
    interim_shown: set = field(default_factory=set)  # advice already sent before the decision
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    greeted: bool = False

    def reset(self) -> None:
        # the audit log is kept across a restart so the whole conversation stays traceable
        self.state = PatientState()
        self.history = QuestionHistory()
        self.pending = None
        self.last_decision = None
        self.leads_shown = set()
        self.interim_shown = set()


class SessionStore:
    def __init__(self):
        self._sessions: Dict[str, Session] = {}
        self._lock = threading.Lock()

    def get(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)

    def get_or_create(self, session_id: str) -> Session:
        with self._lock:
            s = self._sessions.get(session_id)
            if s is None:
                s = Session(session_id)
                self._sessions[session_id] = s
            return s

    def lock(self):
        return self._lock

    def list(self) -> List[Session]:
        return sorted(self._sessions.values(), key=lambda s: s.updated, reverse=True)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
