"""Every message read aloud, for a parent who cannot read, from recordings made in advance
(src/shalamar/voice.py, `for_text`), for any chatbot and the platform's own lines: a stand-in
chatbot with its own recordings, through the platform alone.

- A line with a recording is sent as a voice note before its words; one with a slot ("{words}")
  is matched whatever fills it.
- A message of several recorded lines gets ONE voice note, the recordings joined (oggjoin).
- Voice off stops them; a line reworded since it was recorded is never read aloud.

    uv run pytest tests/features/test_read_aloud_everything.py
"""

from __future__ import annotations

from dataclasses import replace

import pytest
import yaml
from platform_phone import PHONE, Phone
from standin import OTHER, SAMPLE

from shalamar import oggjoin, programmes, voice
from shalamar.items import Item


def _note(path, packets: int) -> None:
    """A tiny mono Opus recording: `packets` frames of 20 ms silence."""
    head = b"OpusHead" + bytes([1, 1]) + (312).to_bytes(2, "little") + (48000).to_bytes(4, "little") + b"\0\0\0"
    tags = b"OpusTags" + (4).to_bytes(4, "little") + b"test" + (0).to_bytes(4, "little")
    silence = b"\xf8\xff\xfe"
    pages = [oggjoin._page(0, 0, 2, [head]), oggjoin._page(1, 0, 0, [tags])]
    pages.append(oggjoin._page(2, 960 * packets, 4, [silence] * packets))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(pages))


@pytest.fixture
def aloud(tmp_path, monkeypatch):
    home = tmp_path / "languages"
    audio = home / "en" / "audio"
    _note(audio / "heard.ogg", 10)
    _note(audio / "first.ogg", 5)
    _note(audio / "second.ogg", 7)
    entries = {
        "heard": {"en": "Sample heard: {words}", "voice": {"en": "Sample heard."}},
        "first": {"en": "Sample: first question"},
        "second": {"en": "Line two."},
    }
    (home / "lines.yaml").write_text(yaml.safe_dump(entries), encoding="utf-8")
    says = {key: voice.spoken_form(voice.words_for(entry, "en") or "", "en") for key, entry in entries.items()}
    (audio / "index.yaml").write_text(yaml.safe_dump(says), encoding="utf-8")
    sample = replace(SAMPLE, languages=tmp_path / "languages")
    phone = Phone(tmp_path, monkeypatch, descriptions=(sample, OTHER))
    monkeypatch.setattr(programmes, "declared", lambda: (sample, OTHER))
    voice._have.cache_clear()
    voice._lines.cache_clear()
    voice._by_id.cache_clear()
    sent: list[dict] = []
    phone.router._upload = lambda path: sent.append(path) or f"MEDIA:{path.name}"
    phone.ready({"sample", "other"})
    phone.say("hi")
    phone.say("1")  # talking to Sample
    yield phone, sent
    voice._have.cache_clear()
    voice._lines.cache_clear()
    voice._by_id.cache_clear()


def _kinds(phone, start: int) -> list[str]:
    return [b["type"] for b in phone.got[start:]]


def test_a_recorded_line_goes_as_a_voice_note_first(check, aloud):
    phone, sent = aloud
    start = len(phone.got)
    phone.say("my child has a cough")
    check("the voice note, then the words", _kinds(phone, start), ["audio", "text"])
    check("the line's own recording, whatever filled its slot", sent[-1].name, "heard.ogg")


def test_several_recorded_lines_go_as_one_joined_note(check, aloud):
    parts = voice.for_text("Sample: first question\n\nLine two.", "en")
    check("both lines found", [p.name for p in parts], ["first.ogg", "second.ogg"])
    out = oggjoin.join(parts, parts[0].parent.parent.parent / "joined.ogg")
    raw = out.read_bytes()
    check("one stream: one header", raw.count(b"OpusHead"), 1)
    check("every frame of both, in order", len(oggjoin.packets(raw)[2:]), 12)


def test_voice_off_stops_them(check, aloud):
    phone, _sent = aloud
    phone.store.set_family_read_aloud(PHONE, False)
    start = len(phone.got)
    phone.say("my child has a cough")
    check("words only", _kinds(phone, start), ["text"])


def test_a_line_with_no_recording_goes_as_words_only(check, aloud):
    check("nothing recorded: nothing read", voice.for_text("Something nobody recorded.", "en"), [])


def test_if_whatsapp_refuses_joined_notes_only_the_first_line_is_read(check, aloud, monkeypatch):
    """The fallback: never several notes for one message, only the first line's
    (a result's headline)."""
    from shalamar import settings

    phone, sent = aloud
    monkeypatch.setenv("VOICE_JOIN", "false")
    settings.get.cache_clear()
    try:
        bodies = phone.router._aloud(PHONE, "Sample: first question\n\nLine two.")
    finally:
        settings.get.cache_clear()
    check("one note, the first line's", (len(bodies), sent[-1].name), (1, "first.ogg"))


def test_whatsapp_uploads_joined_notes_kept_beside_the_database(check, tmp_path, monkeypatch):
    """Joined notes are written beside the database, which need not be inside the project: WhatsApp
    must still upload them, and nothing else from outside the project."""
    from shalamar import settings, whatsapp

    database = tmp_path / "elsewhere" / "triage.db"
    monkeypatch.setattr(settings, "get", lambda: settings.Settings(triage_db=database))
    monkeypatch.setattr(whatsapp, "_upload", lambda path, name: f"id:{path.name}")
    joined = voice.notes_dir(database) / "abc.ogg"
    _note(joined, 3)
    stray = tmp_path / "elsewhere" / "other.ogg"
    _note(stray, 3)
    check("a joined note is uploaded", whatsapp.upload_file(joined), "id:abc.ogg")
    check("any other file outside the project is not", whatsapp.upload_file(stray), None)


def test_if_joining_fails_the_first_line_goes_and_the_words_always(check, aloud, monkeypatch):
    """Review E2: a full disk or a damaged recording never costs the family the words."""
    phone, sent = aloud

    def broken(files, out):
        raise OSError("No space left on device")

    monkeypatch.setattr(oggjoin, "join", broken)
    start = len(phone.got)
    phone.router._items(PHONE, "sample", [Item("text", "Sample: first question\n\nLine two.")])
    check("the first line's note, then the words", _kinds(phone, start), ["audio", "text"])
    check("the first recording alone", sent[-1].name, "first.ogg")


def test_a_joined_note_is_named_by_what_it_holds_and_never_half_written(check, aloud, monkeypatch):
    """Review E3 and E4: a line recorded again makes a new joined note, and a write that stops part
    way leaves nothing that would be sent."""
    phone, _sent = aloud
    parts = voice.for_text("Sample: first question\n\nLine two.", "en")
    first = phone.router._joined(parts)
    _note(parts[1], 9)  # "Line two." recorded again
    second = phone.router._joined(parts)
    check("a new note for the new recording", first != second, True)
    real = oggjoin.join

    def stops(files, out):
        out.write_bytes(b"OggS")
        raise OSError("disk full")

    monkeypatch.setattr(oggjoin, "join", stops)
    _note(parts[0], 4)
    before = sorted(p.name for p in phone.router._voice_dir.iterdir())
    with pytest.raises(OSError):
        phone.router._joined(parts)
    monkeypatch.setattr(oggjoin, "join", real)
    check("nothing left by the write that stopped", sorted(p.name for p in phone.router._voice_dir.iterdir()), before)


def test_a_refused_voice_note_does_not_count_against_the_message(check, aloud, monkeypatch):
    """Review E5: only the words decide whether a message went (a check-in, a reminder)."""
    phone, _sent = aloud
    monkeypatch.setattr(phone.router, "_send", lambda to, body: body["type"] != "audio")
    went = phone.router._items(PHONE, "sample", [Item("text", "Sample: first question")])
    check("the words went: the message went", went, True)


def test_the_chatbots_own_note_is_not_doubled_across_a_picture(check, aloud, tmp_path):
    """Review E8: a chatbot's own voice note, a picture, then the words: one note, the chatbot's."""
    phone, _sent = aloud
    own = tmp_path / "own.ogg"
    _note(own, 3)
    picture = tmp_path / "p.jpg"
    picture.write_bytes(b"\xff\xd8\xff")
    start = len(phone.got)
    phone.router._items(
        PHONE, "sample", [Item("voice", file=own), Item("image", file=picture), Item("text", "Sample: first question")]
    )
    check("one voice note", _kinds(phone, start).count("audio"), 1)


def test_a_number_nobody_registered_gets_one_voice_note_a_day(check, aloud):
    """At most one a day for a number nobody registered; the words always go.
    Counted in memory by a hash of the number, for the day in Pakistan time."""
    phone, _sent = aloud
    stranger = "+923001119999"
    check("the first today", phone.router._unknown_heard(stranger), True)
    check("not a second", phone.router._unknown_heard(stranger), False)
    check("a registered number: no limit", phone.router._unknown_heard(PHONE), True)
    check("nothing kept but a hash", stranger in str(phone.router._heard_today), False)
    phone.router._heard_day = "2026-12-22"
    check("again the next day", phone.router._unknown_heard(stranger), True)
