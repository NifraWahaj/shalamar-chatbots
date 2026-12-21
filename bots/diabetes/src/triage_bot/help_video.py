"""Optional glucometer tutorial video (how to check blood sugar with a meter).

Offered next to the two meter questions only. It is help, not an answer:

  web demo   a WhatsApp-style video card under the question; tap to play.
             The question stays open and can be answered at any time.
  WhatsApp   one extra line under the question text: "Reply VIDEO ...".
             Replying VIDEO sends the MP4 as a WhatsApp video message and then
             the same question again, unchanged.

Asking for the video never answers, re-asks or counts against a question,
changes no patient state and reaches no rule: the orchestrator handles it
before any answer mapping (orchestrator._video_reply). The video itself
gives no clinical advice; it ends by handing the number back to the chat.

Files: media/glucometer_tutorial/ (MP4, poster, Urdu WebVTT, script, and the
source to re-render it, e.g. with Urdu narration).
"""

import re
from pathlib import Path
from typing import Optional

from . import config

MEDIA_DIR = Path(__file__).resolve().parents[2] / "media" / "glucometer_tutorial"
VIDEO_FILE = "glucometer_tutorial_ur.mp4"
FILES = {  # the only files served from MEDIA_DIR
    VIDEO_FILE: "video/mp4",
    "poster.jpg": "image/jpeg",
    "glucometer_tutorial_ur.vtt": "text/vtt; charset=utf-8",
}

# reply words that ask for the video (whole message only)
_REQUEST = {"video", "videos", "vedio", "vidio", "ویڈیو", "وڈیو", "ویڈیو دکھائیں", "video dikhao", "video bhejo",
            "show video", "send video", "watch video"}

TITLE = "How to check your blood sugar with a glucometer"
TITLE_UR = "گلوکومیٹر سے شوگر چیک کرنے کا طریقہ"

# sent with the video (English text + its Urdu voice note)
SENT = ("Here is a short video (in Urdu) showing how to check your blood sugar with a glucometer. "
        "Watching it is optional - answer the question below whenever you're ready.")
SENT_UR = ("یہ ایک مختصر ویڈیو ہے، جس میں دکھایا گیا ہے کہ گلوکومیٹر سے شوگر کیسے چیک کرتے ہیں۔ اسے دیکھنا ضروری "
           "نہیں۔ جب آپ تیار ہوں، نیچے والے سوال کا جواب دے دیں۔")
WA_CAPTION = TITLE_UR + "\n" + TITLE + " (Urdu, 1:47)"
WA_HINT = "▶ Reply *VIDEO* for a short video (Urdu) on how to check your sugar with a glucometer."


def available() -> bool:
    return bool(config.GLUCOMETER_VIDEO) and (MEDIA_DIR / VIDEO_FILE).exists()


def offered_for(question_id: Optional[str]) -> bool:
    return available() and question_id in config.GLUCOMETER_VIDEO_QUESTIONS


def is_request(text: Optional[str]) -> bool:
    t = re.sub(r"[^\w\s]", "", (text or "").strip().lower())
    return re.sub(r"\s+", " ", t).strip() in _REQUEST


def info() -> dict:
    """What the web demo and the WhatsApp adapter need to show / send the video."""
    return {"url": f"/media/{VIDEO_FILE}", "poster": "/media/poster.jpg",
            "captions": "/media/glucometer_tutorial_ur.vtt", "title": TITLE, "title_ur": TITLE_UR,
            "duration": 107, "file": VIDEO_FILE, "wa_caption": WA_CAPTION}


def path(name: str) -> Optional[Path]:
    if name not in FILES:
        return None
    p = MEDIA_DIR / name
    return p if p.exists() else None
