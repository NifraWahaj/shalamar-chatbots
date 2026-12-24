"""Which step answers a message: an emergency first, then what must be settled or was asked for, then the
step the family is at."""

from __future__ import annotations

from collections.abc import Callable

from shalamar import signup
from shalamar.replies import _LANGUAGE, _READ_ALOUD, Reply
from shalamar.typed import _wants_language
from shalamar_paediatrics.conversation.steps import (
    asking,
    back,
    checkin,
    emergency,
    finished,
    identify,
    immunisation,
    locked,
    opening,
    resume,
    switch,
)
from shalamar_paediatrics.conversation.turn import Turn
from shalamar_paediatrics.reading.answers import (
    RESUME_OPTIONS,
    _wants_back,
    _wants_restart,
)
from shalamar_paediatrics.store import Place

# The step that takes the answer at each stage. Any other stage is a check that is over (finished).
STEPS: dict[str, Callable[[Turn, Place, str], list[Reply]]] = {
    "identify": identify.answer,
    "opening": opening.answer,
    "harm_check": opening.harm_answer,
    "asking": asking.answer,
    "immunisation": immunisation.answer,
    "checkin": checkin.answer,
    "checkin_wait": lambda turn, state, text: checkin.first_question(turn, state),
}


def answer(turn: Turn, text: str) -> list[Reply]:
    """The reply to one message. Sign-up (registered, code, language, consent) is the platform's and comes
    before this (src/shalamar/signup.py): only a signed-up number reaches here."""
    text = (text or "").strip()
    # Checked before anything else, at any point in the conversation, for a registered number. A
    # caregiver saying the child is not breathing has told us there is no time for an assessment, and
    # asking their name next would be indefensible.
    if urgent := emergency.typed(turn, text):
        return urgent
    state = turn.place()
    for check in (before_reading, asked_for):
        if (replies := check(turn, state, text)) is not None:
            return replies
    if state is None:
        return identify.begin(turn)
    # A child whose code has not been accepted yet, named at any step: never taken as about
    # another child. Told, in the agreed words, then asked again.
    if (named := locked.named(turn, state, text)) is not None:
        return named
    return STEPS.get(state["stage"], finished.answer)(turn, state, text)


def before_reading(turn: Turn, state: Place | None, text: str) -> list[Reply] | None:
    """What has to be settled before the message can be read as an answer: the chatbot was updated, a doctor's
    chat has just ended, or an earlier choice (carry on or start again, finish or switch) is open. None when
    there is nothing to settle."""
    if state is not None and resume.questions_changed(turn, state):
        return resume.start_over(turn, state)
    if (again := after_doctor(turn, state)) is not None:
        return again
    if state is None:
        return None
    if state["stage"] == "resuming":
        return resume.answer(turn, state, text)
    if state["stage"] == "switch":
        return switch.answer(turn, state, text)
    # A parent who comes back to a half-finished assessment after a long gap is asked which they want,
    # rather than being told: answers about last week's illness must not be folded into this week's. They
    # know whether it is the same illness and we do not. Nothing is thrown away either way: the answers
    # stay on the record.
    if resume.long_gap(turn, state) and not _wants_restart(text) and not _wants_back(text):
        turn.audit("resume_offered", detail=state.get("updated_at", ""))
        turn.move(stage="resuming", paused_stage=state["stage"])
        asked = "You have an assessment already under way. Carry on with it, or start again?"
        return [Reply("choice", asked, {"options": list(RESUME_OPTIONS)})]
    return None


def after_doctor(turn: Turn, state: Place | None) -> list[Reply] | None:
    """The first message after a doctor's chat ended or timed out (during it the platform keeps their
    messages). It may still be meant for the doctor, so it is not taken as an answer: the chatbot asks its
    question again. Only when nothing has been asked since: a check-in or a new question sent after the
    doctor finished is what this message answers (found on a phone test: a check-in's first answer was
    taken as a message for the doctor)."""
    if not turn.store.doctor_chat(turn.channel, turn.sender_id):
        return None
    turn.store.end_doctor(turn.channel, turn.sender_id)
    again = turn.last_question()
    asked_since = turn.store.last_out_kind(turn.channel, turn.sender_id) in ("question", "choice")
    if state is None or state.get("stage") in (None, "done") or not again or asked_since:
        return None
    return [
        Reply("note", turn.engine.rules["doctor_chat"]["back"]),
        Reply(again["kind"], again["text"], again["data"]),
    ]


def asked_for(turn: Turn, state: Place | None, text: str) -> list[Reply] | None:
    """What a family may ask for at any point: the other language, to start again, or to go back. None for
    anything else.

    Starting again is the way out for a parent who cannot answer the question in front of them. Deliberately
    narrow: only an explicit request counts, because "hi" halfway through is usually someone checking the
    line is alive. Going back is for a tapped wrong answer, which is common on a phone."""
    if (other := _wants_language(text)) is not None and other != turn.language():
        return [*switch_language(turn, other), *resume.carry_on(turn, state)]
    if state is None:
        return None
    if _wants_restart(text):
        turn.audit("restarted", detail=state.get("stage", ""))
        if check := state.get("assessment_id"):
            turn.store.abandon_assessment(check)
        turn.clear()
        lost = "Starting again. Nothing you told me is lost - it stays on the record for the clinic."
        return [Reply("note", lost), *identify.begin(turn)]
    if _wants_back(text):
        return back.go_back(turn, state)
    return None


def switch_language(turn: Turn, language: str) -> list[Reply]:
    """ "urdu" / "english", at any point, like the voice words.

    Only how we write to the family changes: the check they are in the middle of, their children and
    everything on the record stay as they are. The reply is rendered in the new language, because
    urdu.for_family reads the stored language after this has set it."""
    block = signup.WORDS["language"]
    picked = next((o for o in block["options"] if o["id"] == language), None)
    if picked is None:
        return []
    turn.store.set_family_language(turn.sender_id, language)
    turn.audit("language_switched", detail=language)
    _LANGUAGE.set(language)
    # The voice notes only exist in some languages: a family with them on who moves to a
    # language we have no recordings for gets the text, and keeps the setting for later.
    _READ_ALOUD.set(turn.reads_aloud())
    return [Reply("note", block["switched"].format(language=picked["in_this"]))]
