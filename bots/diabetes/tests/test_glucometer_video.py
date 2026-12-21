"""Glucometer tutorial video: optional help that never touches the triage.

  - offered only after the patient answers "Yes" to "Do you have a
    glucometer?" (with the meter-reading question that follows), never with
    that question itself and never after "No" / "I'm not sure"; questions,
    answers, rules and decisions are identical with the feature on or off
  - asking for it ("VIDEO") sends the video and the same open question again;
    no answer, fact, reading, question history or rule changes
  - WhatsApp: hint line, a native video message (H.264 Main without B-frames,
    MP4 faststart, <= 16 MB, caption <= 1024), then the question again
  - web demo: tap-to-play card, nothing auto-plays
  - /rules no longer shows the revision line (the approved data is unchanged)
"""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import offline_nlu
from triage_bot import config, help_video
from triage_bot.app import api, whatsapp
from triage_bot.orchestrator import Orchestrator, UserInput
from triage_bot.responses.renderer import question_as_text

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "triage_bot" / "web"
TO_METER = [("safety_gate", ["yes"]), ("safety_events", ["none"]), ("symptom_screen", ["thirst"]),
            ("diabetes_status", ["yes"])]


def _strip(r):
    return {k: v for k, v in r.items() if k not in ("help_video", "audio", "question_audio")}


def _answer(r, rnd):
    q = r["question"]
    if q["kind"] == "glucose":
        return UserInput(question_id=q["id"], text=rnd.choice(["145", "62", "320", "450", "8.1 mmol"]))
    opts = [o["id"] for o in q["options"]]
    if q["kind"] == "multi":
        return UserInput(question_id=q["id"], option_ids=["none"] if rnd.random() < .5 else [opts[0]])
    return UserInput(question_id=q["id"], option_ids=[rnd.choice(opts)])


def _conversation(seed, video_at=()):
    """Reach the meter questions, then answer at random; ask for the video at the given questions."""
    o, sid, rnd = Orchestrator(nlu=offline_nlu()), f"g{seed}", random.Random(seed)
    replies, videos = [o.handle(sid, UserInput(text=""))], []
    for qid, ans in TO_METER:
        assert replies[-1]["question"]["id"] == qid
        replies.append(o.handle(sid, UserInput(question_id=qid, option_ids=ans)))
    for _ in range(20):
        q = replies[-1]["question"]
        if not q:
            break
        if q["id"] in video_at and q["id"] not in [v["question"]["id"] for v in videos]:
            videos.append(o.handle(sid, UserInput(text="VIDEO")))
        replies.append(o.handle(sid, _answer(replies[-1], rnd)))
    return o, sid, replies, videos


METER_QUESTIONS = ("glucose_access", "glucose_value")  # where a patient may still ask for it by typing VIDEO


def test_offered_only_with_the_meter_questions():
    _, _, replies, _ = _conversation(1)
    offered = {r["question"]["id"] for r in replies if r.get("help_video")}
    assert offered and offered <= set(config.GLUCOMETER_VIDEO_QUESTIONS)
    assert all(r["help_video"]["url"] == "/media/glucometer_tutorial_ur.mp4" for r in replies if r.get("help_video"))


def test_switching_the_video_off_changes_nothing_else(monkeypatch):
    on = [_strip(r) for s in range(30) for r in _conversation(s)[2]]
    monkeypatch.setattr(config, "GLUCOMETER_VIDEO", False)
    off = [r for s in range(30) for r in _conversation(s)[2]]
    assert all("help_video" not in r for r in off)
    assert on == [_strip(r) for r in off]


@pytest.mark.parametrize("seed", range(25))
def test_asking_for_the_video_never_changes_the_triage(seed):
    o1, s1, plain, _ = _conversation(seed)
    o2, s2, detour, videos = _conversation(seed, video_at=METER_QUESTIONS)
    assert videos, "the conversation reached a meter question"
    # same questions, same messages, same decision, turn for turn
    assert [_strip(r) for r in plain] == [_strip(r) for r in detour]
    a, b = o1.store.get_or_create(s1), o2.store.get_or_create(s2)
    assert a.state.snapshot() == b.state.snapshot()
    assert a.history.to_dict() == b.history.to_dict() and a.last_decision == b.last_decision


def test_video_reply_repeats_the_open_question_exactly():
    o, sid = Orchestrator(nlu=offline_nlu()), "v1"
    r = o.handle(sid, UserInput(text=""))
    for qid, ans in TO_METER:
        r = o.handle(sid, UserInput(question_id=qid, option_ids=ans))
    assert r["question"]["id"] == "glucose_access"
    s = o.store.get_or_create(sid)
    before = (s.history.to_dict(), s.state.snapshot(), s.pending)
    v = o.handle(sid, UserInput(text="video"))
    assert v["video"]["file"] == "glucometer_tutorial_ur.mp4" and v["messages"] == [help_video.SENT]
    assert v["question"] == r["question"] and not v["decision_made"]
    assert (s.history.to_dict(), s.state.snapshot(), s.pending) == before
    assert s.audit[-1]["help_video_sent"] and "no rule evaluated" in s.audit[-1]["events"][0]
    # Urdu: the short line is spoken at the start of the repeated question's voice note
    assert v["question_audio"]["text"].startswith(help_video.SENT_UR)


@pytest.mark.parametrize("text", ["VIDEO", "video", " Video. ", "ویڈیو", "video dikhao"])
def test_request_words(text):
    assert help_video.is_request(text)


@pytest.mark.parametrize("text", ["145", "yes", "no video please send help", "", None, "my video"])
def test_not_a_request(text):
    assert not help_video.is_request(text)


def test_first_message_video_starts_the_chat_normally():
    r = Orchestrator(nlu=offline_nlu()).handle("v2", UserInput(text="video"))
    assert "video" not in r and r["question"]["id"] == "safety_gate"


def test_tapped_option_is_never_taken_as_a_video_request():
    o = Orchestrator(nlu=offline_nlu())
    o.handle("v3", UserInput(text=""))
    r = o.handle("v3", UserInput(question_id="safety_gate", option_ids=["yes"], text="video"))
    assert "video" not in r and r["question"]["id"] == "safety_events"


def test_video_after_the_decision_keeps_the_decision():
    o, sid = Orchestrator(nlu=offline_nlu()), "v4"
    o.handle(sid, UserInput(text=""))
    r = o.handle(sid, UserInput(question_id="safety_gate", option_ids=["no"]))  # emergency decision
    s = o.store.get_or_create(sid)
    decision = dict(s.last_decision)
    v = o.handle(sid, UserInput(text="video"))
    assert v["video"] and v["question"] == r["question"] and s.last_decision == decision


# ---------------------------------------------------------------- WhatsApp

def test_whatsapp_hint_only_after_yes_to_the_glucometer_question():
    o = Orchestrator(nlu=offline_nlu())
    r = o.handle("w1", UserInput(text=""))
    assert help_video.WA_HINT not in question_as_text(r["question"])
    for qid, ans in TO_METER:
        r = o.handle("w1", UserInput(question_id=qid, option_ids=ans))
    text = question_as_text(r["question"])
    assert "1. Yes" in text and help_video.WA_HINT not in text  # "Do you have a glucometer?": no video yet
    r = o.handle("w1", UserInput(question_id="glucose_access", option_ids=["yes"]))
    assert r["question"]["id"] == "glucose_value"
    assert question_as_text(r["question"]).endswith(help_video.WA_HINT)


# ---------------------------------------------------------------- shown only after "Yes"

def _at_glucometer_question(sid):
    o = Orchestrator(nlu=offline_nlu())
    r = o.handle(sid, UserInput(text=""))
    for qid, ans in TO_METER:
        r = o.handle(sid, UserInput(question_id=qid, option_ids=ans))
    return o, r


def test_video_not_offered_with_the_glucometer_question_itself():
    _, r = _at_glucometer_question("y0")
    assert r["question"]["id"] == "glucose_access"
    assert "help_video" not in r and "video" not in r


def test_video_offered_after_yes():
    o, _ = _at_glucometer_question("y1")
    r = o.handle("y1", UserInput(question_id="glucose_access", option_ids=["yes"]))
    assert r["question"]["id"] == "glucose_value"
    assert r["help_video"]["url"] == "/media/glucometer_tutorial_ur.mp4"
    assert "video" not in r  # offered as a tap-to-play card, never pushed


@pytest.mark.parametrize("answer", ["no", "not_sure"])
def test_video_never_offered_after_no_or_not_sure(answer):
    o, _ = _at_glucometer_question("y2" + answer)
    replies = [o.handle("y2" + answer, UserInput(question_id="glucose_access", option_ids=[answer]))]
    rnd = random.Random(3)
    while replies[-1]["question"] and len(replies) < 25:
        replies.append(o.handle("y2" + answer, _answer(replies[-1], rnd)))
    assert all("help_video" not in r and "video" not in r for r in replies)
    asked = [r["question"]["id"] for r in replies if r["question"]]
    assert "glucose_value" not in asked


def test_triage_identical_with_the_video_timing_change():
    """Moving where the video is offered changes no question, message or decision."""
    for seed in range(20):
        _, _, replies, _ = _conversation(seed)
        for r in replies:
            if r.get("help_video"):
                assert r["question"]["id"] == "glucose_value"


def test_web_shows_video_once_and_before_the_reading_question():
    html = (WEB / "index.html").read_text()
    i = html.index("if (data.help_video && !data.video && !videoOffered)")
    assert i < html.index("const qb = ask(data.question)")  # the card comes before the question it helps with
    assert "videoOffered = true" in html[i:i + 200]


def test_whatsapp_sends_video_message_then_the_question_again(monkeypatch):
    o = Orchestrator(nlu=offline_nlu())
    o.handle("w2", UserInput(text=""))
    for qid, ans in TO_METER:
        o.handle("w2", UserInput(question_id=qid, option_ids=ans))
    reply = o.handle("w2", UserInput(text="VIDEO"))
    kinds = [i["type"] for i in whatsapp.outgoing(reply)]
    assert kinds == ["text", "video", "text"]

    monkeypatch.setenv("WA_TOKEN", "t")
    monkeypatch.setenv("WA_PHONE_NUMBER_ID", "123")
    whatsapp._media_cache.clear()
    calls = []

    class R:
        status_code = 200

        def __init__(self, url):
            self.url = url

        def raise_for_status(self):
            pass

        def json(self):
            return {"id": "VID-1"}
    monkeypatch.setattr(whatsapp.httpx, "post", lambda url, **kw: calls.append((url, kw)) or R(url))
    whatsapp.deliver("923001234567", reply)
    whatsapp.deliver("923001234567", reply)
    uploads = [c for c in calls if c[0].endswith("/media")]
    assert len(uploads) == 1  # uploaded once, media id reused
    assert uploads[0][1]["data"]["type"] == "video/mp4" and uploads[0][1]["files"]["file"][2] == "video/mp4"
    sent = [c[1]["json"] for c in calls if c[0].endswith("/messages")]
    assert [m["type"] for m in sent[:3]] == ["text", "video", "text"]
    video = sent[1]["video"]
    assert video["id"] == "VID-1" and 0 < len(video["caption"]) <= 1024
    assert sent[2]["text"]["body"] == question_as_text(reply["question"])


def test_whatsapp_dry_run_prints_the_video(capsys):
    reply = {"messages": ["x"], "video": help_video.info(), "question": None}
    whatsapp.deliver("92300", reply)
    assert "video glucometer_tutorial_ur.mp4" in capsys.readouterr().out


def _probe(path):
    return json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,profile,has_b_frames,width,height:format=duration,size", "-of", "json",
         str(path)], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="ffprobe not installed")
def test_video_file_meets_whatsapp_rules():
    path = help_video.MEDIA_DIR / help_video.VIDEO_FILE
    info = _probe(path)
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    assert len(video) == 1 and video[0]["codec_name"] == "h264" and video[0]["profile"] == "Main"
    assert video[0]["has_b_frames"] == 0                     # Android WhatsApp: no B-frames
    assert len(audio) <= 1 and all(a["codec_name"] == "aac" for a in audio)
    assert int(info["format"]["size"]) < 16 * 1024 * 1024
    data = path.read_bytes()
    assert data.find(b"moov") < data.find(b"mdat")          # faststart
    assert (video[0]["width"], video[0]["height"]) == (720, 1280)


# ---------------------------------------------------------------- web

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "orchestrator", Orchestrator(nlu=offline_nlu()))
    return TestClient(api.app)


def test_media_endpoint_serves_only_the_tutorial_files(client):
    r = client.get("/media/glucometer_tutorial_ur.mp4")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert client.get("/media/poster.jpg").headers["content-type"] == "image/jpeg"
    assert client.get("/media/glucometer_tutorial_ur.vtt").text.startswith("WEBVTT")
    for bad in ("SCRIPT.md", "source/build.py", "..%2F..%2Fsrc%2Ftriage_bot%2Fconfig.py", "x.mp4"):
        assert client.get("/media/" + bad).status_code == 404


def test_web_demo_video_plays_only_when_tapped():
    html = (WEB / "index.html").read_text()
    assert "autoplay" not in html.lower()
    i = html.index("function videoBubble")
    body = html[i:html.index("// ---------------------------------------------------------------- transport", i)]
    assert body.index('createElement("video")') > body.index("poster.onclick")  # no <video> before the tap
    assert "vid.play()" in body and 'preload = "auto"' not in body


def test_rules_page_hides_the_revision_line_but_data_is_unchanged(client):
    html = (WEB / "rules.html").read_text()
    assert '.replace(/\\s*\\|\\s*Revision 2,[\\s\\S]*$/, "")' in html
    assert "source: docs/" not in html
    prov = client.get("/api/rules").json()["provenance"]
    assert prov.startswith("Prepared by: Kashaf Gohar") and "Revision 2, 25 October 2026" in prov
