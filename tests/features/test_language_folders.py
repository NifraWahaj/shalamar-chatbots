"""Each language in a folder of its own, the platform's and each chatbot's (src/shalamar/languages.py),
and the language a message says it is in.

    uv run pytest tests/features/test_language_folders.py
"""

import logging
from dataclasses import replace

from platform_phone import Phone
from standin import OTHER, SAMPLE

from shalamar import languages, media, plug, programmes, translation
from shalamar.items import Item
from shalamar.paths import ROOT


def test_the_platforms_folder_comes_first(check, tmp_path, monkeypatch):
    monkeypatch.setattr(programmes, "declared", lambda: (replace(SAMPLE, languages=tmp_path), OTHER))
    check("then each chatbot's that has one", languages.folders("ur"), [ROOT / "languages" / "ur", tmp_path / "ur"])


def test_a_recording_is_found_in_its_languages_folder(check, tmp_path, monkeypatch):
    monkeypatch.setattr(programmes, "declared", lambda: (replace(SAMPLE, languages=tmp_path),))
    note = tmp_path / "ur" / "audio" / "cough.ogg"
    note.parent.mkdir(parents=True)
    note.write_bytes(b"x")
    check("by its name", media.find("audio/ur-female/cough.ogg"), note)
    check("not in another language", media.find("audio/en-female/cough.ogg").is_file(), False)
    check("never outside", media.find("audio/ur-female/../lines.yaml").is_file(), False)


def test_a_chatbots_own_words_are_read_from_its_folder(check, tmp_path, monkeypatch):
    monkeypatch.setattr(programmes, "declared", lambda: (replace(SAMPLE, languages=tmp_path),))
    words = 'a.done: {en: "Well done.", ur: "شاباش۔", agreed: [ur]}\na.not_yet: {en: "Not yet.", ur: "ابھی نہیں۔"}\n'
    (tmp_path / "lines.yaml").write_text(words, encoding="utf-8")
    translation._words.cache_clear()
    translation._table.cache_clear()
    try:
        check("agreed", translation.say("Well done.", "ur"), "شاباش۔")
        check("not agreed: in English", translation.say("Not yet.", "ur"), "Not yet.")
        check("with the platform's own", len(translation._words("ur")["messages"]) > 2, True)
    finally:
        translation._words.cache_clear()
        translation._table.cache_clear()


def test_a_folder_that_is_not_there_is_refused(check, tmp_path):
    wrong = plug.description_problem(replace(SAMPLE, languages=tmp_path / "none"))
    check("said when it is loaded", "there is no folder" in str(wrong), True)


def test_a_message_that_does_not_say_its_language_still_goes(check, tmp_path, monkeypatch, caplog):
    phone = Phone(tmp_path, monkeypatch, (SAMPLE,))
    phone.ready({"sample"})
    said = "do not say their language"
    with caplog.at_level(logging.INFO):
        phone.bots["sample"].handle = lambda *a, **k: [Item("text", "In English.", lang="en")]
        check("one that does", (phone.say("a"), said in caplog.text), (["In English."], False))
        phone.bots["sample"].handle = lambda *a, **k: [Item("text", "Untagged.")]
        check("one that does not", phone.say("b") + phone.say("c"), ["Untagged.", "Untagged."])
    check("logged once", caplog.text.count(said), 1)


def test_the_platforms_own_sign_up_is_not_logged_against_the_chatbot(check, tmp_path, monkeypatch, caplog):
    phone = Phone(tmp_path, monkeypatch, (SAMPLE,))
    with caplog.at_level(logging.INFO):
        phone.ready({"sample"})
    check("nothing about the chatbot's messages", "do not say their language" in caplog.text, False)
