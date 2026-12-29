"""The questions read out loud, as WhatsApp voice notes.

    uv run pytest tests/features/test_read_aloud.py

For a parent who cannot read. Asked once, right after the language is chosen, where we have
recordings in it, and the question is itself read aloud. WhatsApp never plays a received voice note by itself, so the note arrives with
the question and the parent taps play once; a "Listen" button would have cost two taps and
defeated the point. A parent can stop them at any time by writing "voice off".

Nothing here is allowed to cost a parent the question: a missing recording, a failed upload or
a family who wrote "voice off" all end with the question going out as text, exactly as before.
"""

from helpers import Chat, OnWhatsApp, as_messages, e

from shalamar import signup, translation, voice, whatsapp
from shalamar.translation import _words
from shalamar.typed import wants_voice


def urdu_words():
    return _words("ur")


from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.paths import LANGUAGES
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.store import SQLiteStore

FOLDERS = ("ur", "en", "pa")
STAFF = {"name": "Nurse Test", "username": "nurse"}
PHONE = "923000007701"
CH = "whatsapp"


def words(replies):
    return " ".join(r.text or "" for r in replies)


def says_how_to_stop(replies) -> bool:
    """The reply tells them how to stop the voice notes, in whichever language they chose."""
    said = words(replies)
    return "voice off" in said or "آواز بند" in said


def says_how_to_start(replies) -> bool:
    """The line that turns the voice back on names the word to write: "voice on", or, in Urdu,
    "آواز آن" (chosen over "آواز چالو")."""
    said = words(replies)
    return "voice on" in said or "آواز آن" in said


def registered(tmp_path, name="aloud.db"):
    store = SQLiteStore(tmp_path / name)
    conv = Chat(Conversation(e, store, require_enrolment=True))
    out = registration.register(store, STAFF, PHONE, "", [{"name": "Zara", "dob": "2024-01-01"}])
    return store, conv, out["codes"][0]["code"]


def to_language(conv, code):
    """The code: the language is asked first, then the consent."""
    conv.handle(CH, PHONE, code)


def choose(conv, language, c=None):
    """The language (and yes to voice notes, helpers.Chat), then agreeing. Returns
    everything said from the language on."""
    said = (c or conv).handle(CH, PHONE, language)
    said += (c or conv).handle(CH, PHONE, "I agree")
    return said + (c or conv).handle(CH, PHONE, "Yes")  # yes to the study


def first_sign_question(conv, store, replies=None, answer="ہاں"):
    """Past "is this about Zara?" and "what is the problem today?" to the first question that
    comes from the rulebook - the only kind that has a recording."""
    out = replies if replies is not None else []
    for reply in (answer, "he has a cough"):
        if store.get_conversation(CH, PHONE).get("pending"):
            break
        out = conv.handle(CH, PHONE, reply)
    pending = store.get_conversation(CH, PHONE).get("pending")
    assert pending, "no rulebook question was reached"
    found = next((r for r in reversed(out) if r.kind == "question"), None)
    assert found is not None, f"pending is {pending} but no question came back"
    return pending, found


def test_the_recordings_are_actually_there(check):
    """The feature is only real if the files exist: every line, in both languages."""
    sets = {v: sorted(p.stem for p in (LANGUAGES / v / "audio").glob("*.ogg")) for v in FOLDERS}
    for name, keys in sets.items():
        check(f"{name} is recorded", len(keys) > 50, True)
    check("the breath count question is among them", "signs.breaths_per_minute.question" in sets["ur"], True)
    check(
        "its instruction is in its voice note, not one of its own",
        "signs.breaths_per_minute.instruction" in sets["ur"],
        False,
    )
    for language in FOLDERS:
        check(
            f"{language} is found by its line id",
            voice.recording("signs.breaths_per_minute.question", language),
            f"audio/{language}-{voice.voice()}/signs.breaths_per_minute.question.ogg",
        )
        check(f"{language} can be read aloud", voice.spoken(language), True)
    check("a language we have not recorded is never offered it", voice.spoken("xx"), False)
    check("nor is a line we never recorded", voice.recording("no_such_sign", "ur"), None)


def test_the_path_on_a_question_is_one_that_really_resolves(check):
    """The bug this test exists for: `media_path` used to keep only the last part of a name, so
    "audio/ur-female/x.ogg" looked for "media/x.ogg", found nothing, and every voice note was
    quietly dropped - with the question still going out, so nothing looked wrong. The other
    tests stub the upload, so only this one would have caught it."""
    from shalamar.media import find
    from shalamar.whatsapp import _MEDIA_TYPES

    for language in FOLDERS:
        name = voice.recording("signs.breaths_per_minute.question", language)
        check(f"{language}: there is a path", bool(name), True)
        path = find(name or "")
        check(f"{language}: it is a real file", path.is_file(), True)
        check(f"{language}: WhatsApp will take its type", _MEDIA_TYPES.get(path.suffix), "audio/ogg")


def test_asked_once_after_the_language_and_read_aloud(check, tmp_path):
    """Whether they want voice notes: after the language, before the consent, in their language."""
    store, conv, code = registered(tmp_path)
    conv.asks_voice = True
    to_language(conv, code)
    asked = conv.handle(CH, PHONE, "Urdu – اردو")
    check("the question alone", [r.kind for r in asked], ["choice"])
    check(
        "in Urdu, saying how to stop them", "آواز میں بھی سنائے جائیں" in words(asked) and says_how_to_stop(asked), True
    )
    check("yes or no", [o["id"] for o in asked[0].data["options"]], ["yes", "no"])
    check("neither", conv.handle(CH, PHONE, "purple")[-1].text, asked[0].text)
    check("nothing chosen yet", store.family_read_aloud(PHONE), None)
    after = conv.handle(CH, PHONE, "yes")
    check("then the consent", "agree" in [o["id"] for o in after[-1].data.get("options", [])], True)
    check("kept", store.family_read_aloud(PHONE), True)
    conv.handle(CH, PHONE, "I agree")
    conv.handle(CH, PHONE, "Yes")  # yes to the study
    sign, question = first_sign_question(conv, store)
    check("spoken", question.data.get("audio"), f"audio/ur-{voice.voice()}/signs.{sign}.question.ogg")


def test_text_only(check, tmp_path):
    store, conv, code = registered(tmp_path)
    conv.asks_voice = True
    to_language(conv, code)
    conv.handle(CH, PHONE, "English")
    changed = conv.handle(CH, PHONE, "urdu")
    check("another language here: asked again in it", "آواز میں بھی سنائے جائیں" in words(changed), True)
    conv.handle(CH, PHONE, "No, text only")
    check("kept", store.family_read_aloud(PHONE), False)
    conv.handle(CH, PHONE, "I agree")
    conv.handle(CH, PHONE, "Yes")  # yes to the study
    check("no recording on a question", first_sign_question(conv, store)[1].data.get("audio"), None)


def test_a_punjabi_family_hears_punjabi(check, tmp_path):
    """Its words are drafts, and what has none is in Urdu, not English."""
    store, conv, code = registered(tmp_path)
    to_language(conv, code)
    choose(conv, "Punjabi – پنجابی")
    sign, question = first_sign_question(conv, store)
    check("spoken", question.data.get("audio"), f"audio/pa-{voice.voice()}/signs.{sign}.question.ogg")
    check(
        "written in Punjabi", "پیتا" in question.text or "بچے نوں" in question.text or "بچے نے" in question.text, True
    )
    check("yes in Punjabi is understood", conv.handle(CH, PHONE, "آہو")[-1].text != question.text, True)
    check(
        "a line with no Punjabi",
        translation.say(
            "You're welcome. If you are worried about Zara again, send Hi to start a new check.", "pa"
        ).isascii(),
        False,
    )


def test_a_voice_note_with_every_question(check, tmp_path):
    store, conv, code = registered(tmp_path)
    to_language(conv, code)
    choose(conv, "Urdu – اردو")
    sign, question = first_sign_question(conv, store)
    check(
        "the question carries its recording",
        question.data.get("audio"),
        f"audio/ur-{voice.voice()}/signs.{sign}.question.ogg",
    )

    real = whatsapp.upload_file
    whatsapp.upload_file = lambda path: "MEDIA-1"
    kinds = [m["type"] for m in as_messages([question])]
    check("WhatsApp gets the voice note before the words", kinds, ["audio", "interactive"])
    whatsapp.upload_file = lambda path: None
    check(
        "and a failed upload still sends the question",
        [m["type"] for m in as_messages([question])],
        ["interactive"],
    )
    whatsapp.upload_file = real


def test_the_language_question_is_read_aloud_in_urdu(check, tmp_path, monkeypatch):
    # The chatbot's greeting in every language when it has that recording, else the Urdu question.
    real_recording = voice.recording
    spoken = f"audio/ur-{voice.voice()}/language.switched.ogg"  # any that is there
    first = {("description.welcome", "ur"), ("language.spoken", "ur")}
    monkeypatch.setattr(voice, "recording", lambda k, c: spoken if (k, c) in first else real_recording(k, c))
    _store, conv, code = registered(tmp_path)
    asked = next(r for r in conv.handle(CH, PHONE, code) if r.kind == "choice")
    check("its Urdu voice note", asked.data.get("audio"), spoken)
    real = whatsapp.upload_file
    whatsapp.upload_file = lambda path: "MEDIA-1"
    check("sent on WhatsApp before the question", next(m["type"] for m in as_messages([asked])), "audio")
    whatsapp.upload_file = real


def test_a_family_that_turned_them_off_stays_off(check, tmp_path):
    store, chat, code = registered(tmp_path)
    conv = OnWhatsApp(chat.conv)
    to_language(conv, code)
    choose(conv, "Urdu – اردو")
    out = conv.handle(CH, PHONE, "voice off")
    check("the choice is kept", store.family_read_aloud(PHONE), False)
    check("they are told how to turn them on", says_how_to_start(out), True)
    _, question = first_sign_question(conv, store)
    check("no recording on the question", question.data.get("audio"), None)
    store.clear_conversation(CH, PHONE)
    again = conv.handle(CH, PHONE, "urdu")
    check("choosing the language again does not turn them back on", store.family_read_aloud(PHONE), False)
    check("nor says they are on", "سوال آواز میں بھی" in words(again), False)


def test_a_parent_can_stop_them_at_any_time(check, tmp_path):
    store, chat, code = registered(tmp_path)
    conv = OnWhatsApp(chat.conv)
    to_language(conv, code)
    choose(conv, "Urdu – اردو")

    _, spoken = first_sign_question(conv, store)
    check("the check starts with the questions read aloud", bool(spoken.data.get("audio")), True)

    off = conv.handle(CH, PHONE, "voice off")
    check("turned off mid-check", store.family_read_aloud(PHONE), False)
    check("and said so, with the way back", says_how_to_start(off), True)
    # "Yes, they can drink": the check goes on to its next question.
    nxt = conv.handle(CH, PHONE, "ہاں")
    silent = next(r for r in reversed(nxt) if r.kind == "question")
    check("the questions carry on, without a recording", silent.data.get("audio"), None)
    check("and the check was not interrupted by switching them off", bool(silent.text), True)

    on = conv.handle(CH, PHONE, "آواز چالو")
    check("Urdu turns them back on", store.family_read_aloud(PHONE), True)
    check("and says how to stop them again", says_how_to_stop(on), True)
    conv.handle(CH, PHONE, "awaz band")
    check("Roman Urdu turns them off", store.family_read_aloud(PHONE), False)


def test_the_words_are_a_whole_message_not_a_word_inside_one(check):
    check("'voice off' on its own", wants_voice("voice off"), False)
    check("'Voice Off!' too", wants_voice("Voice Off!"), False)
    check("'voice on'", wants_voice("voice on"), True)
    check("but not inside a sentence about the child", wants_voice("her voice is off today"), None)
    check("nor a plain answer", wants_voice("yes"), None)


def test_an_urdu_family_is_told_in_urdu(check):
    """Every Urdu line is agreed before a family sees it. The line telling a family how to
    turn the voice notes back on uses "آواز آن" (what people say for devices), chosen over
    "آواز چالو", which sounded unnatural."""

    book = urdu_words()
    for said in (
        signup.WORDS["read_aloud"]["question"],
        signup.WORDS["read_aloud"]["turned_on"],
        signup.WORDS["language"]["spoken"],
    ):
        check(f"{said[:30]}... is agreed", book["messages"][said]["agreed"], True)
        check(f"and {said[:30]}... is said in Urdu", translation.say(said, "ur") != said, True)

    # The last one agreed: it tells a family to write "آواز آن", the word chosen over
    # "آواز چالو". The word in the line and the word the chatbot answers to have to be the
    # same one, or a family does exactly as it is told and nothing happens.
    back_on = signup.WORDS["read_aloud"]["turned_off"]
    check("turning them back on is agreed too", book["messages"][back_on]["agreed"], True)
    check("and said in Urdu", "آواز آن" in translation.say(back_on, "ur"), True)
    check("the word it asks for turns the voice on", wants_voice("آواز آن"), True)
    check("the word turned down still works", wants_voice("آواز چالو"), True)
    check("and the Urdu for off still turns it off", wants_voice("آواز بند"), False)


def test_language_question_is_asked_in_both_languages(check, tmp_path):
    """Asked before the family has chosen a language, so in English and Urdu."""
    _store, conv, code = registered(tmp_path)
    out = conv.handle(CH, PHONE, code)
    said = words(out)
    check("asked in English", "Which language would you like to use?" in said, True)
    check("and in Urdu", "آپ کون سی زبان استعمال کرنا چاہیں گے؟" in said, True)


def test_the_study_is_asked_apart_and_is_a_choice(check, tmp_path):
    """After agreeing to use the chatbot: the study, which says it is their choice and that the chatbot
    helps them the same either way. A no carries on, and is kept out of the study."""
    store, conv, code = registered(tmp_path)
    conv.handle(CH, PHONE, code)
    consent = words(conv.handle(CH, PHONE, "English"))
    check("the consent does not ask about the study", "study" in consent, False)
    said = words(conv.handle(CH, PHONE, "I agree"))
    check("then the study", "may be used in a research study" in said, True)
    check("says it is their choice", "It is your choice." in said, True)
    check("says no changes nothing", "the chatbot will still help you in the same way" in said, True)
    after = words(conv.handle(CH, PHONE, "No"))
    check("a no is told it is kept out", "will not be used in the study" in after, True)
    check("and the chatbot carries on", "Is this about" in after, True)
    check("kept as a no", store.study(PHONE, "paediatrics"), False)


def test_consent_fits_in_a_whatsapp_button_message(check, tmp_path):
    """WhatsApp refuses a message with buttons over 1,024 characters (Meta error 131009). The
    consent is now one short message in the family's own language."""
    for language, name in (("English", "en.db"), ("Urdu", "ur.db")):
        _store, conv, code = registered(tmp_path, name)
        conv.handle(CH, PHONE, code)
        out = conv.handle(CH, PHONE, language)
        choices = [r for r in out if r.kind == "choice"]
        check(f"{language}: one message, with the buttons", len(choices), 1)
        check(f"{language}: within WhatsApp's limit", len(choices[0].text) <= 1024, True)
        labels = [o["label"] for o in choices[0].data["options"]]
        check(f"{language}: buttons within 20 characters", all(len(x) <= 20 for x in labels), True)
