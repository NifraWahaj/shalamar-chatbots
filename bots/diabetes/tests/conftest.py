"""Shared helpers. Tests run fully offline: the LLM extractor is disabled."""

import pytest

from triage_bot.engine.triage import run_triage
from triage_bot.nlu.extractor import HybridExtractor
from triage_bot.nlu.llm import LLMExtractor
from triage_bot.orchestrator import Orchestrator, UserInput
from triage_bot.questions.selector import QuestionHistory
from triage_bot.rules.evaluator import evaluate_all
from triage_bot.readings.glucose import make_reading
from triage_bot.state.models import GlucoseReading, PatientState


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WA_APP_SECRET", raising=False)
    monkeypatch.delenv("WA_TOKEN", raising=False)
    monkeypatch.delenv("WA_REMINDER_TEMPLATE", raising=False)


@pytest.fixture(autouse=True)
def _diacare_db(tmp_path, monkeypatch):
    """DiaCare patient data goes to a throwaway database in every test, never the real one."""
    from triage_bot.app import patient_api
    monkeypatch.setenv("DIACARE_DB", str(tmp_path / "diacare-test.db"))
    monkeypatch.setattr(patient_api.state, "store", None)
    monkeypatch.setattr(patient_api.state, "scheduler", None)


def mg(value: float) -> GlucoseReading:
    return make_reading(value, "mg/dL", str(value))


HI = GlucoseReading(kind="HI", raw="HI")
LO = GlucoseReading(kind="LO", raw="LO")


def make_state(glucose=None, **values) -> PatientState:
    """glucose: a number (mg/dL), a GlucoseReading, "none" (no reading available) or None (not asked)."""
    if isinstance(glucose, (int, float)):
        glucose = mg(glucose)
    if glucose == "none":
        values.setdefault("glucose_reading_available", False)
        glucose = None
    return PatientState.from_values(glucose=glucose, **values)


def statuses(**values) -> dict:
    return {k: v.status.value for k, v in evaluate_all(make_state(**values)).items()}


def triage(history=None, **values):
    return run_triage(make_state(**values), history or QuestionHistory())


def offline_nlu() -> HybridExtractor:
    return HybridExtractor(llm=LLMExtractor(api_key="", transport=None))


# everything a screened, diagnosed, awake patient without other symptoms has said.
# tests start from this and change only what they are about.
SAFE_BASELINE = dict(
    awake_answering_swallowing=True, responding_normally=True, cannot_be_woken=False, unconscious=False,
    seizure=False, unable_to_swallow=False, very_drowsy=False,
    shaking=False, sweating=False, hunger=False, confused_or_drowsy=False,
    thirst=False, frequent_urination=False, fatigue=False, blurred_vision=False,
    vomiting=False, abdominal_pain=False, breathing_changes=False, unable_to_drink=False, fruity_breath=False,
    foot_problem=False, has_diabetes_diagnosis=True,
)


def baseline(**overrides) -> dict:
    d = dict(SAFE_BASELINE)
    d.update(overrides)
    return d


class Chat:
    """Drive the orchestrator the way the web UI does."""

    def __init__(self, sid="t"):
        self.o = Orchestrator(nlu=offline_nlu())
        self.sid = sid
        self.last = None
        self.asked = []

    def _send(self, inp: UserInput) -> dict:
        self.last = self.o.handle(self.sid, inp)
        if self.last["question"]:
            self.asked.append(self.last["question"]["id"])
        return self.last

    def say(self, text: str) -> dict:
        return self._send(UserInput(text=text, question_id=self.qid if self.last else None))

    def answer(self, *steps):
        """Run a list of steps: a str is typed, a list/tuple is tapped options."""
        for st in steps:
            if isinstance(st, str):
                self.say(st)
            else:
                assert self.qid is not None, f"no question open for step {st}"
                self.pick(*st)
        return self.last

    def pick(self, *option_ids, other=None) -> dict:
        qid = self.last["question"]["id"] if self.last and self.last["question"] else None
        return self._send(UserInput(question_id=qid, option_ids=list(option_ids), other_text=other))

    @property
    def qid(self):
        return self.last["question"]["id"] if self.last and self.last["question"] else None

    @property
    def session(self):
        return self.o.store.get(self.sid)

    @property
    def decision(self):
        return self.session.last_decision

    @property
    def tier(self):
        return self.decision["tier"] if self.decision else None

    def text(self) -> str:
        return "\n".join(self.last["messages"]) + ("\n" + self.last["question"]["text"] if self.last["question"] else "")


@pytest.fixture
def chat():
    return Chat()


# the opening that every non-emergency journey shares: awake/answering/swallowing,
# no passing out / fit / drowsiness
SAFE_OPENING = (["yes"], ["none"])
