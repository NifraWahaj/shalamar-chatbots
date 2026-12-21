"""The diabetes chatbot through its adapter: message in, ordered messages out, sessions on disk.

uv run pytest tests/bots/diabetes/test_adapter.py
"""

from pathlib import Path

import pytest

from diabetes_bot import DiabetesBot, Outgoing

PATIENT = "923001112233"


def texts(items: list[Outgoing]) -> list[str]:
    return [i.text for i in items if i.kind == "text"]


@pytest.fixture
def bot(tmp_path: Path) -> DiabetesBot:
    return DiabetesBot(tmp_path)


def test_first_message_greets_and_asks_with_urdu_voice_notes(bot: DiabetesBot) -> None:
    out = bot.handle(PATIENT, "hi")
    assert out[0].kind == "text" and "Shalamar Diabetes Helper" in out[0].text
    voices = [i for i in out if i.kind == "voice"]
    assert voices, "the greeting and the question come with Urdu voice notes"
    assert all(v.file is not None and v.file.suffix == ".ogg" and v.file.is_file() for v in voices)
    question = texts(out)[-1]
    assert "\n1. " in question, "a question is sent as numbered options, answered by typing the number"
    assert out[-1].kind == "voice", "the question's voice note comes right after it"


def test_a_typed_number_answers_the_question(bot: DiabetesBot) -> None:
    first = texts(bot.handle(PATIENT, "hi"))[-1]
    second = texts(bot.handle(PATIENT, "1"))[-1]
    assert second != first


def test_a_tapped_option_id_is_read_as_that_option(tmp_path: Path) -> None:
    from triage_bot.questions.definitions import QUESTIONS_BY_ID  # only to name the first option

    typed, tapped = DiabetesBot(tmp_path / "typed"), DiabetesBot(tmp_path / "tapped")
    typed.handle(PATIENT, "hi")
    tapped.handle(PATIENT, "hi")
    question = tapped._bot.store.get(PATIENT).pending.question_id
    first = QUESTIONS_BY_ID[question].options[0].id
    assert texts(tapped.handle(PATIENT, reply_id=f"{question}:{first}")) == texts(typed.handle(PATIENT, "1"))


def test_sessions_live_in_the_bots_own_file_and_survive_a_restart(tmp_path: Path) -> None:
    one = DiabetesBot(tmp_path)
    one.handle(PATIENT, "hi")
    assert (tmp_path / "diabetes.db").is_file()
    after_restart = texts(DiabetesBot(tmp_path).handle(PATIENT, "1"))

    same_process = DiabetesBot(tmp_path / "control")
    same_process.handle(PATIENT, "hi")
    assert after_restart == texts(same_process.handle(PATIENT, "1"))
    assert not any("Shalamar Diabetes Helper" in t for t in after_restart), "not greeted again"


def test_the_external_text_reader_stays_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "set-in-the-environment")
    assert DiabetesBot(tmp_path)._bot.nlu.llm.available is False


def test_video_on_request_sends_the_glucometer_tutorial(bot: DiabetesBot) -> None:
    bot.handle(PATIENT, "hi")
    video = [i for i in bot.handle(PATIENT, "video") if i.kind == "video"]
    assert len(video) == 1 and video[0].file is not None
    assert video[0].file.suffix == ".mp4" and video[0].file.is_file()


def test_voice_notes_can_be_left_out(tmp_path: Path) -> None:
    out = DiabetesBot(tmp_path, voice=False).handle(PATIENT, "hi")
    assert out and all(i.kind == "text" for i in out)
