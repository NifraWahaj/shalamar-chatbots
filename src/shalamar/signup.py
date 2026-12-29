"""
Signing a number up, for every chatbot on the shared number: the platform's, not any chatbot's.

1. **Registered?** A number staff have not registered, or have switched off, gets two lines and
   nothing else, whatever it sends: the same either way, so a stranger cannot learn whether a
   number is registered. What it wrote is not kept.
2. **Its code.** A registered number is let in by one of its codes (src/shalamar/codes.py), for any
   programme. Until then every message, an emergency's included, gets only the sign-up reply.
   Five wrong codes stop the number trying for a while.
3. **Once in:** what cannot wait is answered before anything else is asked. If every chatbot whose code
   is accepted is stopped for the family or paused, they are told that (`not_available`, the router's);
   otherwise one that is on may answer an emergency.
4. **Each chatbot's consent**, the first time the number uses it: its own words, from its description
   (src/shalamar/plug.py). A family that does not agree is asked nothing more. Then, if it has a
   study, the study question: yes or no, the chatbot carries on either way, and only a yes puts
   the family in the study export. The number's language is asked just before the first consent,
   once, in every language together, and then, once, whether they want what the chatbot writes
   read aloud too (only in a language with recordings).

A chatbot takes part through optional hooks, each answered by its own words:
`answer_first(channel, number, text)`, `subject_label(subject)`, `begin(channel, number)` after its consent, `codes_accepted(channel, number, subjects)`
once signed up, `wrong_code(channel, number)` for a wrong code sent while signed up, and
`case_now(channel, number)`: the case the number is on now, which sign-up's messages are kept under.

Each answer says which programme it is about (`Said.programme`): the one whose hook spoke, or whose
language, voice notes or consent is asked; else the number's first. The router lays it out and tags its buttons
as that chatbot does (src/shalamar/router.py).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextvars import ContextVar
from typing import Any, NamedTuple

from shalamar import access as acc
from shalamar import auth, chatlog, codes, languages, lines, programmes, translation, voice
from shalamar.codes import codes_in
from shalamar.paths import ROOT
from shalamar.plug import Description
from shalamar.replies import _LANGUAGE, _READ_ALOUD, Reply
from shalamar.typed import _tidy, _wants_language, wants_voice

WORDS = lines.load((ROOT / "knowledge" / "platform.yaml").read_text(encoding="utf-8"), ROOT / "languages")
LANGUAGE = "language"
VOICE = "voice:"  # + the programme
CONSENT = "consent:"  # + the programme
STUDY = "study:"  # + the programme
# A message the chatbot cannot open (a voice note, a photo) while a sign-up question waits: said
# above the question, asked again.
UNREADABLE_MID_CHECK = lines.line(ROOT / "languages", "signup.unreadable")

_AGREE_WORDS = (
    "1",
    "agree",
    "i agree",
    "yes",
    "ok",
    "okay",
    "متفق ہوں",
    "میں متفق ہوں",
    "i agree / متفق ہوں",
    "haan",
    "han",
    "ji",
    "ji haan",
    "theek hai",
    "theek",
    "thik hai",
    "ٹھیک ہے",
    "ہاں",
    "جی",
    "جی ہاں",
    "aho",
    "aaho",
    "آہو",
)
_DECLINE_WORDS = (
    "2",
    "decline",
    "no",
    "i do not agree",
    "i don't agree",
    "dont agree",
    "don't agree",
    "نہیں",
    "nahi",
    "nahin",
    "متفق نہیں",
    "میں متفق نہیں ہوں",
    "i don't agree / نہیں",
    "نئیں",
)


# The programme the answer being made is about (Said.programme): set as it is made, per thread.
_ABOUT: ContextVar[str | None] = ContextVar("signup_about", default=None)
# Whether the codes in the message being answered were right (any of them), for the log.
_CODES_RIGHT: ContextVar[bool] = ContextVar("signup_codes_right", default=False)


class Said(NamedTuple):
    """Sign-up's whole answer to a message, and the programme it is about (None: none yet)."""

    replies: list[Reply]
    programme: str | None


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


class SignUp:
    def __init__(
        self,
        store: Any,
        described: Mapping[str, Description],
        hooks: Callable[[str], Any],
        *,
        not_available: Callable[[str, str, str | None], str] = lambda _number, _programme, _text: "",
        require_enrolment: bool = True,
    ) -> None:
        """`described`: the programmes on the number, in their order; `hooks(programme)`: that
        programme's chatbot (or what stands for it), whose optional hooks are used;
        `not_available(number, programme, text)`: what a family is told while that chatbot is stopped
        for them or paused, "" while it is on."""
        self.store, self.described, self._hooks = store, described, hooks
        self._not_available = not_available
        self.require_enrolment = require_enrolment

    # ---- what the router asks ----------------------------------------------------------------
    def gate(self, channel: str, number: str, text: str | None, what: str = "") -> Said | None:
        """The whole answer while the number is not in, or a code or the language is being
        answered; None when the message is for a chatbot (or for its consent: `pending`). `text` None:
        a message it cannot open, `what` it is ("sent a voice note")."""
        if not self.require_enrolment:
            return None
        return self._speaking(number, self._first(number), lambda: self._gate(channel, number, text, what))

    def pending(self, channel: str, number: str, text: str | None, programme: str, what: str = "") -> Said | None:
        """The language and the voice notes, then this programme's consent, while any is still to be
        given: the whole answer. None once they are."""
        if not self.require_enrolment or self.signed_up(number, programme):
            return None
        return self._speaking(number, programme, lambda: self._pending(channel, number, text, programme, what))

    def signed_up(self, number: str, programme: str) -> bool:
        """Its consent agreed and its study question answered, if it has one (the language is asked on
        the way to them, so a number that agreed before the language was asked is not asked it now)."""
        if not self.require_enrolment:
            return True
        if self.store.consent(number, programme) != "agreed":
            return False
        return not self.described[programme].study_question or self.store.study(number, programme) is not None

    # ---- the steps -----------------------------------------------------------------------------
    def _speaking(self, number: str, about: str | None, answer: Callable[[], list[Reply] | None]) -> Said | None:
        """In the number's language (its buttons too), and voice notes as it has them set. `about`:
        the programme the answer is about unless it turns out to be another's."""
        language = self.store.family_language(number)
        token = _LANGUAGE.set(language)
        aloud = _READ_ALOUD.set(bool(language) and self.store.family_read_aloud(number) is not False
                                and voice.spoken(language))  # fmt: skip
        about_token = _ABOUT.set(about)
        try:
            replies = answer()
            return None if replies is None else Said(translation.for_family(self.store, number, replies), _ABOUT.get())
        finally:
            _LANGUAGE.reset(token)
            _READ_ALOUD.reset(aloud)
            _ABOUT.reset(about_token)

    def _record(self, channel: str, number: str, text: str | None, replies: list[Reply], **kw: Any) -> None:
        """Sign-up's exchange in the message log, under the case the number is on now with the
        chatbot the answer is about (its `case_now`)."""
        programme = _ABOUT.get() or self._first(number)
        case_now = getattr(self._hooks(programme), "case_now", None) if programme else None
        chatlog.record(
            self.store,
            channel,
            number,
            text,
            replies,
            programme=programme or "",
            case=case_now(channel, number) if case_now else None,
            **kw,
        )

    def _said_by(self, programme: str, hook: str, *args: Any) -> Any:
        """A chatbot's sign-up hook, if it has it (None if not); words it gives make the answer
        about its programme."""
        call = getattr(self._hooks(programme), hook, None)
        if call is None:
            return None
        out = call(*args)
        if out:
            _ABOUT.set(programme)
        return out

    def _gate(self, channel: str, number: str, text: str | None, what: str) -> list[Reply] | None:
        record = self.store.enrolment(number)
        state = acc.state_of(record)
        said = text if text is not None else f"({what})"  # as the conversation staff see shows it
        if state in (acc.UNKNOWN, acc.DISABLED):
            replies = [Reply("note", line) for line in WORDS["not_registered"]]
            self.store.audit("access_denied", channel=channel, sender_id=number, detail=state)
            # Switched off too: only that it wrote, as for a number nobody registered.
            self._record(channel, number, said, replies, unregistered=True)
            return replies
        typed = codes_in(text or "")
        if state == acc.AWAITING_OTP:
            _CODES_RIGHT.set(False)
            replies = self._before_access(channel, number, text or "", typed, record)
            self._record(channel, number, self._kept(text, what, typed), replies)
            return replies
        # In. What cannot wait is answered first, while the number is still signing up, or before codes
        # are taken: not while its chatbots are paused, say.
        in_sign_up = self.store.signup_asking(number) is not None or not all(
            self.signed_up(number, p) for p in self._programmes(number)
        )
        if (typed or in_sign_up) and (shut := self._shut(number, said)):
            kept = chatlog.may_keep(self.store, number, said, typed=text is not None, programme=_ABOUT.get())
            self._record(channel, number, kept, shut)
            return shut
        if (typed or in_sign_up) and (first := self._answer_first(channel, number, said)):
            kept = chatlog.may_keep(self.store, number, said, typed=text is not None, programme=_ABOUT.get())
            self._record(channel, number, kept, first)
            return first
        if typed and (taken := self._codes(channel, number, typed, record)) is not None:
            self._record(channel, number, self._kept(text, what, typed) if in_sign_up else text, taken)
            return taken
        if (self.store.signup_asking(number) or "").startswith(LANGUAGE):
            if text is None:
                return self._unreadable(channel, number, what)
            chosen = _language_choice(text) is not None
            replies = self._language(channel, number, text)
            self._record(channel, number, text if chosen or not in_sign_up else chatlog.BEFORE_CONSENT, replies)
            return replies
        # A consent waiting is answered on the way to its chatbot (pending), which opens it after.
        return None

    @staticmethod
    def _kept(text: str | None, what: str, typed: list[str]) -> str:
        """What the log keeps of a message sent before consent: that a code was sent and whether
        it was right, or only that something was written; a message it cannot open as what it
        was ("(sent a voice note)")."""
        if text is None:
            return f"({what})"
        if typed or acc.looks_like_code(text):
            return chatlog.CODE_ACCEPTED if _CODES_RIGHT.get() else chatlog.CODE_NOT_ACCEPTED
        return chatlog.BEFORE_CONSENT

    def _shut(self, number: str, text: str) -> list[Reply] | None:
        """What to say when every chatbot this number may use is stopped for its family or paused."""
        mine = [p for p in self._programmes(number) if self.store.programme_unlocked(number, p)]
        household = self.store.family_of("phone", number)
        if not mine or not all(self.store.paused_for(p, number) or self.store.held(household, p) for p in mine):
            return None
        line = self._not_available(number, mine[0], text)
        if line:
            _ABOUT.set(mine[0])
        return [Reply("note", line)] if line else None

    def _answer_first(self, channel: str, number: str, text: str) -> list[Reply] | None:
        mine = [p for p in self._programmes(number) if self.store.programme_unlocked(number, p)]
        household = self.store.family_of(channel, number)
        for programme in mine:
            if self.store.paused_for(programme, number) or (household and self.store.held(household, programme)):
                continue
            if replies := self._said_by(programme, "answer_first", channel, number, text):
                return replies
        return None

    def _programmes(self, number: str) -> list[str]:
        mine = self.store.programmes(number)
        return [p for p in self.described if p in mine]

    def _before_access(self, channel: str, number: str, text: str, typed: list[str], record: dict) -> list[Reply]:
        """A registered number that has not sent its code: the sign-up reply, and nothing else."""
        if typed:
            got = self._codes(channel, number, typed, record)
            if got is not None:
                # In now: what cannot wait (paused, stopped) comes before the next question.
                if acc.state_of(self.store.enrolment(number)) == acc.ACTIVE and (
                    first := self._shut(number, text) or self._answer_first(channel, number, text)
                ):
                    return first
                return got
            # A single code that is no one's: _codes has counted it already, so only the lock is
            # looked at again (this try may have been the last).
            return self._locked(channel, number) or [Reply("question", acc.WRONG_CODE)]
        # Only a code lets a number in. Before a language is chosen, so in every language together.
        if acc.looks_like_code(text):
            if locked := self._locked(channel, number):
                return locked
            self._wrong(channel, number, 1)
            return [Reply("question", acc.WRONG_CODE)]
        if any(c.isdigit() for c in text):
            # Meant as a code but not one ("4444", "3838h"): told it is wrong, but not counted as a
            # try, since it cannot be anyone's code.
            return [Reply("question", acc.WRONG_CODE)]
        return [Reply("question", acc.SEND_CODE)]

    # ---- codes ---------------------------------------------------------------------------------
    # A six-digit code is one in a million, which is only safe while a number gets a few tries.
    # So a number stops after five wrong codes: otherwise a number that knew a registered
    # family's phone could work through every code.

    def _locked(self, channel: str, number: str) -> list[Reply] | None:
        if not auth.is_locked(self.store.family_signin(number)):
            return None
        self.store.audit("access_code_locked", channel=channel, sender_id=number)
        return [Reply("note", acc.TOO_MANY_TRIES)]

    def _wrong(self, channel: str, number: str, wrong: int, detail: str = "") -> None:
        self.store.audit("access_code_rejected", channel=channel, sender_id=number, detail=detail)
        gate = self.store.family_signin(number)
        failures = int(gate["failures"]) + wrong
        locked = auth.lock_until() if failures >= acc.MAX_CODE_TRIES else None
        self.store.set_family_signin(number, 0 if locked else failures, locked)

    def _codes(self, channel: str, number: str, typed: list[str], record: dict) -> list[Reply] | None:
        """A message that is only codes, one or several (a family sends one per child). Each right
        one lets its subject be used. None: a single code that is no one's, for the next step."""
        if locked := self._locked(channel, number):
            return locked
        found, wrong = [], 0
        for code in typed:
            rows = codes.matching(self.store, number, code)
            if rows:
                codes.accept(self.store, number, rows[0], channel)
                self._said_by(rows[0]["programme"], "code_accepted", channel, number, rows[0]["subject"])
                found.append(rows[0])
            else:
                wrong += 1
        if len(typed) == 1 and not found:
            # Not this number's code: it still counts as a try, or a stranger could sift the whole
            # million one code at a time.
            self._wrong(channel, number, 1, "1 of 1")
            if acc.state_of(record) == acc.ACTIVE:
                for programme in self._programmes(number):
                    if replies := self._said_by(programme, "wrong_code", channel, number):
                        return replies
            return None
        _CODES_RIGHT.set(bool(found))
        if found:
            self.store.set_family_signin(number, 0, None)  # a right code clears the count
        if wrong:
            self._wrong(channel, number, wrong, f"{wrong} of {len(typed)}")
        replies = []
        if len(found) > 1:
            names = [self._label(r) for r in found]
            replies.append(Reply("note", WORDS["codes"]["accepted_many"].format(names=_join(names))))
        if wrong:
            replies.append(
                Reply(
                    "note", WORDS["codes"]["wrong_one"] if wrong == 1 else WORDS["codes"]["wrong_many"].format(n=wrong)
                )
            )
        if not found:
            return replies
        programme = found[0]["programme"]
        if not self.signed_up(number, programme):
            return replies + self._ask_next(channel, number, programme)
        # Signed up: the chatbot carries on from here, the notes above in hand.
        _ABOUT.set(programme)
        subjects = [r["subject"] for r in found if r["programme"] == programme]
        said = self._said_by(programme, "codes_accepted", channel, number, subjects, replies)
        return replies if said is None else said

    def _label(self, row: dict) -> str:
        hook = getattr(self._hooks(row["programme"]), "subject_label", None)
        if hook:
            return hook(row["subject"])
        person = self.store.person(row["programme"], row["subject"])
        return (person or {"values": {}})["values"].get("name") or programmes.name(row["programme"])

    # ---- the language, then the consent ----------------------------------------------------------
    def _pending(self, channel: str, number: str, text: str | None, programme: str, what: str) -> list[Reply]:
        asking = self.store.signup_asking(number) or ""
        waiting = (CONSENT + programme, STUDY + programme, VOICE + programme, f"{LANGUAGE}:{programme}", LANGUAGE)
        if text is None and asking in waiting:
            return self._unreadable(channel, number, what)
        text = text if text is not None else f"({what})"
        if self.store.family_language(number) is None:
            kept = text if _language_choice(text) is not None else chatlog.BEFORE_CONSENT
            replies = self._language(channel, number, text, programme)
        else:
            asking = self.store.signup_asking(number) or ""
            if asking == CONSENT + programme:
                d = self.described[programme]
                answer = _wants_language(text) is not None or _consent_answer(text, d) is not None
                kept = text if answer else chatlog.BEFORE_CONSENT
                replies = self._consent(channel, number, text, programme)
            elif asking == STUDY + programme:
                answer = _wants_language(text) is not None or _study_answer(text, self.described[programme]) is not None
                kept = text if answer else chatlog.BEFORE_CONSENT
                replies = self._study(channel, number, text, programme)
            elif asking == VOICE + programme:
                answer = _wants_language(text) is not None or _voice_answer(text) is not None
                kept = text if answer else chatlog.BEFORE_CONSENT
                replies = self._voice(channel, number, text, programme)
            else:
                kept = chatlog.BEFORE_CONSENT
                replies = self._ask_next(channel, number, programme)
        self._record(channel, number, kept, replies)
        return replies

    def _unreadable(self, channel: str, number: str, what: str) -> list[Reply]:
        """A voice note, photo or anything else it cannot open, while a sign-up question waits: the
        question again, under the chatbot's own line on what to do if the child is very unwell
        (the first time for this question only)."""
        asking = self.store.signup_asking(number) or ""
        programme = asking.split(":", 1)[1] if ":" in asking else self._first(number)
        if asking.startswith((CONSENT, STUDY, VOICE)) and programme:
            question = self._ask_next(channel, number, programme)
        else:
            question = [self._ask_language(number, programme)]
        note: str = str(UNREADABLE_MID_CHECK)
        urgent = getattr(self._hooks(programme), "unreadable_urgent", "") if programme else ""
        if urgent and not self.store.signup_told(number):
            note = f"{urgent}\n\n{UNREADABLE_MID_CHECK}"
            self.store.set_signup_told(number)
        replies = [Reply("note", note), *question]
        self._record(channel, number, f"({what})", replies)
        return replies

    def _ask_next(self, channel: str, number: str, programme: str) -> list[Reply]:
        """The consent, short and in the number's own language: the language is asked first (the
        consent in every language together was too much to read)."""
        if self.store.family_language(number) is None:
            return [self._ask_language(number, programme)]
        if self.store.family_read_aloud(number) is None and voice.spoken(self.store.family_language(number)):
            return [self._ask_voice(number, programme)]
        d = self.described[programme]
        _ABOUT.set(programme)
        if self.store.consent(number, programme) == "agreed":
            return [self._ask_study(number, programme)]
        self.store.set_signup_asking(number, CONSENT + programme)
        options = [
            translation.button({"id": "agree", "label": d.consent_agree}, _LANGUAGE.get()),
            translation.button({"id": "decline", "label": d.consent_decline}, _LANGUAGE.get()),
        ]
        return [Reply("choice", d.consent, {"options": options})]

    def _ask_study(self, number: str, programme: str) -> Reply:
        """The chatbot's study question, once its consent is agreed: either answer carries on."""
        d = self.described[programme]
        self.store.set_signup_asking(number, STUDY + programme)
        options = [
            translation.button({"id": "study_yes", "label": d.study_yes}, _LANGUAGE.get()),
            translation.button({"id": "study_no", "label": d.study_no}, _LANGUAGE.get()),
        ]
        return Reply("choice", d.study_question, {"options": options})

    def _study(self, channel: str, number: str, text: str, programme: str) -> list[Reply]:
        """The answer to the study question, then the chatbot opens: a no is told it is kept out of
        the study, and nothing else changes."""
        d = self.described[programme]
        _ABOUT.set(programme)
        if switched := self._switched(channel, number, text):
            return [switched, self._ask_study(number, programme)]
        answer = _study_answer(text, d)
        if answer is None:
            return [self._ask_study(number, programme)]
        self.store.set_study(number, programme, answer)
        self.store.set_signup_asking(number, None)
        self.store.audit(
            "study_agreed" if answer else "study_declined", channel=channel, sender_id=number, detail=programme
        )
        said = d.consent_thanks if answer else d.study_declined
        return [Reply("note", said), *(self._said_by(programme, "begin", channel, number) or [])]

    def _ask_language(self, number: str, programme: str | None = None) -> Reply:
        block = WORDS["language"]
        # The chatbot's greeting, the first time only: not again when the question is repeated.
        again = (self.store.signup_asking(number) or "").startswith(LANGUAGE)
        welcome = self.described[programme].welcome if programme and not again else ""
        if programme:
            _ABOUT.set(programme)
        self.store.set_signup_asking(number, LANGUAGE + (f":{programme}" if programme else ""))
        options = [{"id": o["id"], "label": o["label"]} for o in language_options()]
        # The hint goes with the question: this is the one moment a family is certainly reading
        # English, so it is the one chance to tell them the words that change it back. Asked
        # before the family has chosen, so the question is in every language.
        question = translation.in_every_language(block["question"])
        data: dict = {"options": options}
        # Read aloud with it, for a parent who cannot read the question: the first language but
        # English that has its recording. The chatbot's greeting, when it has one of its own, instead.
        ids = [i for i in (getattr(welcome, "id", None), block["spoken"].id) if i]
        spoken = (voice.recording(i, code) for i in ids for code in languages.others())
        if sound := next((s for s in spoken if s), None):
            data["audio"] = sound
        return Reply("choice", "\n\n".join(x for x in (welcome, question, block["explain"]) if x), data)

    def _ask_voice(self, number: str, programme: str) -> Reply:
        """Whether they want voice notes as well: asked once, in their language, and itself read aloud
        (nothing chosen is on), for a parent who cannot read it."""
        block = WORDS["read_aloud"]
        _ABOUT.set(programme)
        self.store.set_signup_asking(number, VOICE + programme)
        options = [translation.button({"id": i, "label": block[i]}, _LANGUAGE.get()) for i in ("yes", "no")]
        return Reply("choice", f"{block['question']}\n\n{block['explain']}", {"options": options})

    def _voice(self, channel: str, number: str, text: str, programme: str) -> list[Reply]:
        """The answer to it, then the consent."""
        if switched := self._switched(channel, number, text):
            return [switched, self._ask_voice(number, programme)]
        wanted = _voice_answer(text)
        if wanted is None:
            return [Reply("note", WORDS["read_aloud"]["retry"]), self._ask_voice(number, programme)]
        self.store.set_family_read_aloud(number, wanted)
        self.store.audit("read_aloud_chosen", channel=channel, sender_id=number, detail="on" if wanted else "off")
        _READ_ALOUD.set(wanted)
        return self._ask_next(channel, number, programme)

    def _switched(self, channel: str, number: str, text: str) -> Reply | None:
        """ "urdu" or "english" typed at a sign-up question: the number's language from here, and the line
        that says so. None if it is not that."""
        if (language := _wants_language(text)) is None:
            return None
        self.store.set_family_language(number, language)
        self.store.audit("language_switched", channel=channel, sender_id=number, detail=language)
        _LANGUAGE.set(language)
        picked = next(o for o in language_options() if o["id"] == language)
        return Reply("note", WORDS["language"]["switched"].format(language=picked["in_this"]))

    def _language(self, channel: str, number: str, text: str, programme: str | None = None) -> list[Reply]:
        """The answer to the language question (asked first if it was not)."""
        asking = self.store.signup_asking(number) or ""
        programme = programme or (asking.split(":", 1)[1] if ":" in asking else None) or self._first(number)
        if not asking.startswith(LANGUAGE):
            return [self._ask_language(number, programme)]
        block = WORDS["language"]
        picked = _language_choice(text)
        if picked is None:
            # Before a language is chosen: in every language, as the question is.
            retry = translation.in_every_language(block["retry"])
            return [Reply("note", retry), self._ask_language(number, programme)]
        self.store.set_family_language(number, picked["id"])
        self.store.set_signup_asking(number, None)
        self.store.audit("language_chosen", channel=channel, sender_id=number, detail=picked["id"])
        _LANGUAGE.set(picked["id"])
        _READ_ALOUD.set(self.store.family_read_aloud(number) is not False and voice.spoken(picked["id"]))
        replies: list[Reply] = []
        if programme:
            _ABOUT.set(programme)
            if not self.signed_up(number, programme):
                return replies + self._ask_next(channel, number, programme)
            replies += self._said_by(programme, "begin", channel, number) or []
        return replies

    def _first(self, number: str) -> str | None:
        mine = self._programmes(number)
        return mine[0] if mine else None

    def _consent(self, channel: str, number: str, text: str, programme: str) -> list[Reply]:
        d = self.described[programme]
        _ABOUT.set(programme)
        if switched := self._switched(channel, number, text):
            return [switched, *self._ask_next(channel, number, programme)]  # again, in that language
        answer = _consent_answer(text, d)
        if answer == "agreed":
            self.store.set_consent(number, programme, "agreed")
            self.store.set_signup_asking(number, None)
            self.store.audit("consent_given", channel=channel, sender_id=number, detail=programme)
            if d.study_question and self.store.study(number, programme) is None:
                return [self._ask_study(number, programme)]
            # The thanks says what the chatbot is, so its usual opening line is not repeated.
            return [Reply("note", d.consent_thanks), *(self._said_by(programme, "begin", channel, number) or [])]
        if answer == "declined":
            self.store.set_consent(number, programme, "declined")
            self.store.set_signup_asking(number, None)
            self.store.audit("consent_declined", channel=channel, sender_id=number, detail=programme)
            return [Reply("note", d.consent_declined)]
        return self._ask_next(channel, number, programme)


def language_options() -> list[dict]:
    """The language question's buttons, one for each language of languages/languages.yaml in its
    order: its code, its label (knowledge/platform.yaml), its name in English and in itself,
    and the words that pick it (what switches to it, or its number)."""
    return [
        {
            "id": code,
            "label": WORDS["language"]["labels"][code],
            "name": languages.name(code),
            "in_this": str(languages.about(code).get("own_name") or languages.name(code)),
            "words": [*(str(w) for w in languages.about(code).get("switch") or []), str(i)],
        }
        for i, code in enumerate(languages.codes(), 1)
    ]


def _language_choice(text: str) -> dict | None:
    """The language option this answer picks, if it picks one."""
    t = _tidy(text)
    return next(
        (o for o in language_options() if t in (o["id"], _tidy(o["label"]), *[_tidy(w) for w in o["words"]])),
        None,
    )


def _voice_answer(text: str) -> bool | None:
    """Whether they want the voice notes, if this answers it: a button, yes or no in any language, or
    "voice on" and "voice off" themselves."""
    if (written := wants_voice(text)) is not None:
        return written
    t = _tidy(text)
    for wanted, option, plain in ((True, "yes", _AGREE_WORDS), (False, "no", _DECLINE_WORDS)):
        # Yes and no alone: "I agree" is for the consent, which has not been read yet.
        words = [w for w in plain if not any(part in w for part in ("agree", "decline", "متفق"))]
        line = str(WORDS["read_aloud"][option])
        labels = {_tidy(line), *(_tidy(translation.say(line, code)) for code in languages.others())}
        if t in (option, *words) or t in labels:
            return wanted
    return None


def _study_answer(text: str, d: Any) -> bool | None:
    """Yes or no to the study, if this answers it: its buttons, in any language, or yes and no."""
    t = _tidy(text)
    for answer, label, plain in ((True, d.study_yes, _AGREE_WORDS), (False, d.study_no, _DECLINE_WORDS)):
        labels = {_tidy(label), *(_tidy(translation.say(label, code)) for code in languages.others())}
        if t in labels or t in (*(_tidy(w) for w in plain), "study_yes" if answer else "study_no"):
            return answer
    return None


def _consent_answer(text: str, d: Any) -> str | None:
    """'agreed' or 'declined', if this answers the consent."""
    t = text.strip().lower().replace("’", "'")
    if t in (*_AGREE_WORDS, d.consent_agree.lower()):
        return "agreed"
    if t in (*_DECLINE_WORDS, d.consent_decline.lower()):
        return "declined"
    return None
