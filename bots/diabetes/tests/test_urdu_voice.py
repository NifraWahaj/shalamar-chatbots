"""Urdu voice notes: accessibility only. These tests check that

  - the chatbot's own behaviour is untouched (same English text, same
    questions, same decisions with the audio layer on)
  - every question, option and patient instruction has an Urdu script, and
    every script normalises to speakable Urdu (numbers, units, abbreviations)
  - each voice note says what the text it follows says, in the same parts
  - audio files are WhatsApp voice-note format (Ogg / Opus / mono) and are
    cached, served by id, and never auto-played in the web demo
  - WhatsApp gets a separate native voice message after each text

Synthesis uses a stand-in Piper voice (tests/standin_voice.py: same model
interface, tones instead of speech) because the real voice is not part of the
test environment.
"""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import make_state, mg, offline_nlu
from triage_bot import config, orchestrator as orch_mod
from triage_bot.app import api, whatsapp
from triage_bot.orchestrator import Orchestrator, UserInput
from triage_bot.questions.definitions import QUESTIONS
from triage_bot.responses import renderer, templates as T
from triage_bot.responses.renderer import Rendered
from triage_bot.speech import catalog, normalize as N, urdu as U, voice as V
from triage_bot.speech.audio import PiperEngine, VoiceStore

WEB = Path(__file__).resolve().parents[1] / "src" / "triage_bot" / "web" / "index.html"


# ---------------------------------------------------------------- Urdu scripts

def test_urdu_mirrors_every_template_part():
    assert len(U.INTRO) == len(T.INTRO)
    assert U.CARDS.keys() == T.CARDS.keys()
    for k in T.CARDS:
        assert U.CARDS[k].rank == T.CARDS[k].rank, k
        assert [e[0] for e in U.CARDS[k].escalations] == [e[0] for e in T.CARDS[k].escalations], k
    assert U.EMERGENCY_FRAMING.keys() == T.EMERGENCY_FRAMING.keys()
    assert U.NET.keys() == T.NET.keys()
    assert U.SAFE_FALLBACK.keys() == T.SAFE_FALLBACK.keys()


def test_every_question_and_option_has_urdu():
    for q in QUESTIONS:
        u = U.QUESTIONS[q.id]
        assert {o.id for o in q.options} == set(u["options"]), q.id
        assert bool(q.lead_in) == bool(u.get("lead_in")), q.id
        assert bool(q.clarify_text) == bool(u.get("clarify")), q.id
        assert ("{pending_value}" in q.text) == ("{pending_value}" in u["text"]), q.id


def test_every_voice_note_is_speakable_urdu():
    scripts = catalog.fixed_scripts() + list(catalog.conversation_scripts(150))
    assert len(scripts) > 100
    for s in scripts:
        spoken = N.to_speech(s)  # raises if a Latin letter or digit is left
        assert spoken and N.segments(spoken)
        assert not re.search(r"[A-Za-z0-9۰-۹*]", spoken)


@pytest.mark.parametrize("script, spoken", [
    ("70 mg/dL سے کم", "ستر ملی گرام فی ڈیسی لیٹر سے کم۔"),
    ("ریڈنگ 54 mg/dL", "ریڈنگ چون ملی گرام فی ڈیسی لیٹر۔"),
    ("8.1 mmol/L", "آٹھ اعشاریہ ایک ملی مول فی لیٹر۔"),
    ("خون کے کیٹونز: 3.0 یا زیادہ", "خون کے کیٹونز: تین اعشاریہ صفر یا زیادہ۔"),
    ("اسٹرپ: 2+", "اسٹرپ: دو پلس۔"),
    ("3-4 چمچ", "تین سے چار چمچ۔"),
    ("24 سے 48 گھنٹے", "چوبیس سے اڑتالیس گھنٹے۔"),
    ("ابھی Rescue 1122 پر کال کریں", "ابھی ریسکیو ون ون ٹو ٹو پر کال کریں۔"),
    ("HbA1c ٹیسٹ", "ایچ بی اے ون سی ٹیسٹ۔"),
    ("BHU یا OPD", "بی ایچ یو یا او پی ڈی۔"),
    ("میٹر پر HI لکھا ہے", "میٹر پر ہائی لکھا ہے۔"),
    ("150 ml", "ایک سو پچاس ملی لیٹر۔"),
    ("2 cm سے زیادہ", "دو سینٹی میٹر سے زیادہ۔"),
    ("۱۵ گرام", "پندرہ گرام۔"),
    ("*آج ہی* ڈاکٹر کو دکھائیں\n- پہلی بات\n- دوسری بات", "آج ہی ڈاکٹر کو دکھائیں۔ پہلی بات۔ دوسری بات۔"),
])
def test_pronunciation_of_numbers_units_and_terms(script, spoken):
    assert N.to_speech(script) == spoken


@pytest.mark.parametrize("n, words", [(0, "صفر"), (15, "پندرہ"), (54, "چون"), (70, "ستر"), (99, "ننانوے"),
                                      (145, "ایک سو پینتالیس"), (250, "دو سو پچاس"), (300, "تین سو"),
                                      (1250, "ایک ہزار دو سو پچاس"), (100000, "ایک لاکھ")])
def test_number_words(n, words):
    assert N.number_words(n) == words


def test_unspeakable_script_is_rejected():
    with pytest.raises(ValueError):
        N.to_speech("please call the doctor")


# ---------------------------------------------------------------- the chatbot is unchanged

def _journeys(n, voice=None):
    o = Orchestrator(nlu=offline_nlu(), voice=voice)
    for seed in range(n):
        rnd = random.Random(seed)
        sid = f"j{seed}"
        reply = o.handle(sid, UserInput(text=""))
        yield reply
        for _ in range(25):
            q = reply["question"]
            if not q:
                break
            opts = [x["id"] for x in q["options"]]
            if q["kind"] == "glucose":
                inp = UserInput(text=rnd.choice(["45", "62", "180", "250", "320", "450", "8.1 mmol", "HI"]),
                                question_id=q["id"])
            elif q["kind"] == "multi":
                boxes = [x for x in opts if x not in ("none", "not_sure", "other")]
                inp = UserInput(question_id=q["id"], option_ids=["none"] if rnd.random() < 0.5 else
                                rnd.sample(boxes, k=min(len(boxes), rnd.choice([1, 2]))))
            else:
                inp = UserInput(question_id=q["id"], option_ids=[rnd.choice(opts)])
            reply = o.handle(sid, inp)
            yield reply


def test_urdu_composition_never_falls_back(monkeypatch):
    """The Urdu cards have the same parts as the English ones in every decision reached."""
    def strict(outcome, state, already=frozenset()):
        return renderer._compose(outcome, state, already, (T, U))  # raises LanguageMismatch
    monkeypatch.setattr(orch_mod, "decision_pairs", strict)
    decisions = 0
    for reply in _journeys(250):
        assert len(reply["audio"]) == len(reply["messages"])
        if reply.get("decision_index") is not None:
            decisions += 1
            assert reply["audio"][reply["decision_index"]] is not None
    assert decisions > 100


def test_english_text_identical_to_renderer_without_urdu(monkeypatch):
    """decision_pairs()[i][0] is exactly decision_messages()[i]: the audio layer changes no English."""
    seen = []
    real = renderer.decision_pairs

    def spy(outcome, state, already=frozenset()):
        pairs = real(outcome, state, already)
        assert [p[0] for p in pairs] == renderer.decision_messages(outcome, state, already)
        seen.append(len(pairs))
        return pairs
    monkeypatch.setattr(orch_mod, "decision_pairs", spy)
    for _ in _journeys(150):
        pass
    assert len(seen) > 50


def test_voice_switch_changes_only_the_audio_fields(monkeypatch):
    on = list(_journeys(60))
    monkeypatch.setattr(config, "URDU_VOICE_NOTES", False)
    off = list(_journeys(60))
    assert len(on) == len(off)
    for a, b in zip(on, off):
        assert {k: v for k, v in a.items() if k not in ("audio", "question_audio")} == b
        assert "audio" not in b


# ---------------------------------------------------------------- which note follows which text

def _run(o, sid, *inputs):
    reply = o.handle(sid, UserInput(text=""))
    for inp in inputs:
        reply = o.handle(sid, inp)
    return reply


def test_intro_is_one_voice_note_and_question_has_its_own():
    r = Orchestrator(nlu=offline_nlu()).handle("v1", UserInput(text=""))
    assert len(r["messages"]) == 3 and r["audio"][:2] == [None, None]
    assert r["audio"][2]["text"] == "\n\n".join(U.INTRO)
    qa = r["question_audio"]["text"]
    assert qa.startswith(U.QUESTIONS["safety_gate"]["text"])
    assert "نمبر 1: ہاں۔" in qa and "نمبر 3: مجھے یقین نہیں۔" in qa
    assert "کچھ اور" not in qa  # the hidden free-text option is not read out


def test_lead_in_is_spoken_with_its_question():
    o = Orchestrator(nlu=offline_nlu())
    r = _run(o, "v2", UserInput(question_id="safety_gate", option_ids=["yes"]),
             UserInput(question_id="safety_events", option_ids=["none"]))
    assert r["question"]["id"] == "symptom_screen"
    assert r["messages"][-1] == "Thank you. Now tell me what's going on."
    assert r["audio"][-1] is None
    assert r["question_audio"]["text"].startswith(U.QUESTIONS["symptom_screen"]["lead_in"] + "\n\n")


def test_spoken_options_match_the_options_shown():
    """Multi-select lists shrink as answers are known; the spoken numbers follow the shown list."""
    state = make_state(thirst=True, fatigue=True)
    q = next(q for q in QUESTIONS if q.id == "symptom_screen")
    payload = renderer.question_payload(q, state, False)
    script = V.question_script(payload, False, state)
    labels = [U.QUESTIONS["symptom_screen"]["options"][o["id"]] for o in payload["options"]]
    for i, label in enumerate(labels, 1):
        assert f"نمبر {i}: {label}۔" in script
    assert U.QUESTIONS["symptom_screen"]["options"]["thirst"] not in script


def test_decision_closing_line_joins_the_last_voice_note():
    o = Orchestrator(nlu=offline_nlu())
    r = _run(o, "v3", UserInput(question_id="safety_gate", option_ids=["no"]))
    # emergency: one message, one voice note, no closing line
    assert r["decision_made"] and len(r["audio"]) == len(r["messages"])
    assert r["audio"][0]["text"].startswith(U.EMERGENCY_HEAD)
    found = False
    for reply in _journeys(80):
        if reply["decision_made"] and reply["messages"] and reply["messages"][-1] == T.CLOSING:
            assert reply["audio"][-1] is None
            last = max(i for i, a in enumerate(reply["audio"]) if a)
            assert reply["audio"][last]["text"].endswith(U.CLOSING)
            found = True
    assert found


def test_reading_acknowledgement_is_spoken_first_in_the_next_note():
    o = Orchestrator(nlu=offline_nlu())
    r = o.handle("v4", UserInput(text=""))
    for qid, ans in (("safety_gate", ["yes"]), ("safety_events", ["none"]), ("symptom_screen", ["thirst"]),
                     ("diabetes_status", ["yes"]), ("glucose_access", ["yes"])):
        while r["question"]["id"] != qid:
            q = r["question"]
            r = o.handle("v4", UserInput(question_id=q["id"], option_ids=[q["options"][0]["id"]]))
        r = o.handle("v4", UserInput(question_id=qid, option_ids=ans))
        if r["question"] and r["question"]["id"] == "glucose_value":
            break
    r = o.handle("v4", UserInput(question_id="glucose_value", text="450"))
    i = r["messages"].index("Thanks - I've noted *450 mg/dL*.")
    assert r["audio"][i] is None
    nxt = next(a for a in r["audio"][i + 1:] + [r["question_audio"]] if a)
    assert nxt["text"].startswith("شکریہ، میں نے 450 mg/dL نوٹ کر لیا ہے۔")
    assert "چار سو پچاس ملی گرام فی ڈیسی لیٹر" in N.to_speech(nxt["text"])


def test_guard_replacement_is_spoken_as_the_safe_fallback():
    out = Rendered()
    out.add("You have diabetic ketoacidosis.", fallback_tier=3, speech="کچھ اور")
    assert out.messages[0] == T.SAFE_FALLBACK[3]
    assert out.speech[0] == U.SAFE_FALLBACK[3]


def test_urdu_has_no_dose_or_diagnosis_wording():
    """G2 / G3 in Urdu: no dose units for medicines, no named diagnoses (the English guard can't read Urdu)."""
    banned = ["یونٹ انسولین", "خوراک بڑھا", "خوراک کم", "آپ کو ذیابیطس ہے", "کیٹو ایسڈوسس", "ہائپوگلیسیمیا",
              "انفیکشن ہے", "گینگرین"]
    for s in catalog.fixed_scripts() + list(catalog.conversation_scripts(100)):
        for b in banned:
            assert b not in s, (b, s)


# ---------------------------------------------------------------- audio files

@pytest.fixture(scope="module")
def store(tmp_path_factory):
    pytest.importorskip("onnx")
    pytest.importorskip("piper")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg / ffprobe not installed")
    root = tmp_path_factory.mktemp("urdu")
    from standin_voice import make_standin_voice
    return VoiceStore(root / "audio", PiperEngine(make_standin_voice(root / "voice")))


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_name,channels,sample_rate:format=format_name,duration", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_voice_note_is_whatsapp_voice_format(store):
    note = store.note(U.EMERGENCY_HEAD)
    info = _probe(store.path(note["id"], "ogg"))
    assert info["format"]["format_name"] == "ogg"
    assert info["streams"][0]["codec_name"] == "opus" and info["streams"][0]["channels"] == 1
    assert abs(float(info["format"]["duration"]) - note["duration"]) < 0.3
    assert store.path(note["id"], "ogg").stat().st_size < 16 * 1024 * 1024
    mp3 = _probe(store.path(note["id"], "mp3"))
    assert mp3["streams"][0]["codec_name"] == "mp3" and mp3["streams"][0]["channels"] == 1
    assert note["url"] == f"/audio/{note['id']}.ogg" and note["url_mp3"] == f"/audio/{note['id']}.mp3"


def test_sentences_are_synthesised_once_and_reused(store, monkeypatch):
    store.note(U.EMERGENCY_HEAD + "\n\n" + U.EMERGENCY_WHERE)
    calls = []
    real = store.engine.synth
    monkeypatch.setattr(store.engine, "synth", lambda t: calls.append(t) or real(t))
    again = store.note(U.EMERGENCY_HEAD + "\n\n" + U.EMERGENCY_WHERE)
    reordered = store.note(U.EMERGENCY_WHERE + "\n\n" + U.EMERGENCY_HEAD)  # new note, cached sentences
    assert calls == [] and again and reordered and again["id"] != reordered["id"]


def test_prerendered_audio_works_without_the_model(store):
    known = store.note(U.CLOSING)
    offline = VoiceStore(store.root, engine=None)  # e.g. a server without Piper installed
    assert offline.note(U.CLOSING)["id"] == known["id"]
    assert offline.note("یہ جملہ پہلے کبھی نہیں بنا۔") is None  # no model: no voice note, never an error


def test_note_ids_cannot_escape_the_audio_folder(store):
    for bad in ("../manifest", "x" * 20, "", "0" * 19):
        assert store.path(bad, "ogg") is None
    assert store.path(store.note(U.CLOSING)["id"], "wav") is None


# ---------------------------------------------------------------- web API

@pytest.fixture
def client(monkeypatch, store):
    monkeypatch.setattr(api, "voice_store", store)
    monkeypatch.setattr(api, "orchestrator", Orchestrator(nlu=offline_nlu(), voice=store))
    return TestClient(api.app)


def test_chat_reply_carries_playable_notes(client):
    r = client.post("/chat", json={"session_id": "w1", "text": ""}).json()
    assert r["audio"][2]["url"].startswith("/audio/") and r["question_audio"]["url"]
    got = client.get(r["question_audio"]["url"])
    assert got.status_code == 200 and got.headers["content-type"] == "audio/ogg"
    assert "immutable" in got.headers["cache-control"]
    assert client.get(r["question_audio"]["url_mp3"]).headers["content-type"] == "audio/mpeg"
    assert client.get("/audio/0123456789abcdef0123.ogg").status_code == 404
    assert client.get("/audio/..%2Fmanifest.json").status_code == 404
    assert client.get("/health").json()["urdu_voice"]["voice_notes"] >= 2


def test_web_demo_never_autoplays():
    html = WEB.read_text()
    assert "autoplay" not in html.lower()
    assert 'preload = "none"' in html
    assert "canPlayType('audio/ogg; codecs=\"opus\"')" in html
    # every .play() call sits inside a tap handler (voice notes, and the optional glucometer video)
    starts = [m.start() for m in re.finditer(r"\.play\(\)", html)]
    assert len(starts) == 2
    for i in starts:
        handler = max(html.rfind("play.onclick", 0, i), html.rfind("poster.onclick", 0, i))
        assert handler != -1 and i - handler < 1200 and "\n  };" not in html[handler:i]


# ---------------------------------------------------------------- WhatsApp

def test_whatsapp_sends_each_voice_note_right_after_its_text(client, store):
    reply = api.orchestrator.handle("wa1", UserInput(text=""))
    items = whatsapp.outgoing(reply)
    kinds = [i["type"] for i in items]
    assert kinds == ["text", "text", "text", "voice", "text", "voice"]
    assert items[3]["note"]["text"] == "\n\n".join(U.INTRO)
    assert items[4]["body"].startswith(T.INTRO[0]) is False and "1. Yes" in items[4]["body"]
    # the English texts are exactly what the text-only channel sends
    assert [i["body"] for i in items if i["type"] == "text"] == whatsapp.outgoing_texts(reply)


def test_whatsapp_voice_message_payload_and_upload(client, store, monkeypatch):
    monkeypatch.setenv("WA_TOKEN", "t")
    monkeypatch.setenv("WA_PHONE_NUMBER_ID", "123")
    whatsapp._media_cache.clear()
    calls = []

    class R:
        def __init__(self, url):
            self.status_code = 200
            self.url = url

        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "MEDIA-1"} if self.url.endswith("/media") else {"messages": [{"id": "wamid"}]}

    def post(url, **kw):
        calls.append((url, kw))
        return R(url)
    monkeypatch.setattr(whatsapp.httpx, "post", post)
    reply = api.orchestrator.handle("wa2", UserInput(text=""))
    whatsapp.deliver("923001234567", reply, store)
    whatsapp.deliver("923001234567", api.orchestrator.handle("wa3", UserInput(text="")), store)

    uploads = [c for c in calls if c[0].endswith("/media")]
    assert len(uploads) == 2  # intro note + question note, uploaded once, reused for the second chat
    assert uploads[0][1]["data"] == {"messaging_product": "whatsapp", "type": "audio/ogg"}
    assert uploads[0][1]["files"]["file"][2] == "audio/ogg"
    sent = [c[1]["json"] for c in calls if c[0].endswith("/messages")]
    voice = [m for m in sent if m["type"] == "audio"]
    assert voice[0] == {"messaging_product": "whatsapp", "recipient_type": "individual", "to": "923001234567",
                        "type": "audio", "audio": {"id": "MEDIA-1", "voice": True}}
    assert "caption" not in voice[0]["audio"]
    # order: 3 intro texts, intro voice note, question text, question voice note
    assert [m["type"] for m in sent[:6]] == ["text", "text", "text", "audio", "text", "audio"]


def test_whatsapp_voice_notes_can_be_switched_off(client, store, monkeypatch, capsys):
    monkeypatch.setenv("WA_URDU_VOICE_NOTES", "0")
    whatsapp.deliver("92300", api.orchestrator.handle("wa4", UserInput(text="")), store)
    out = capsys.readouterr().out
    assert "voice note" not in out and out.count("[whatsapp dry-run]") == 4


def test_webhook_sends_text_then_voice_in_dry_run(client, capsys):
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"from": "92301", "id": "m1", "type": "text", "text": {"body": "hi"}}]}}]}]}
    assert client.post("/webhook", json=payload).status_code == 200
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.startswith("[whatsapp dry-run]")]
    assert "voice note" in lines[3] and "voice=true" in lines[3] and "voice note" in lines[5]
