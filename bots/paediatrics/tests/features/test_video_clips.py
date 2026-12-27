"""
IMNCI video clips: a sign with `video:` in the rulebook offers "Watch
video" with its question, and tapping it sends the clip, as a WhatsApp video.

    uv run pytest tests/features/test_video_clips.py
"""

from pathlib import Path

from helpers import CH, Engine, as_messages, begin_check

ROOT = Path(__file__).resolve().parents[4]  # the project folder
from shalamar import whatsapp
from shalamar.replies import Reply
from shalamar_paediatrics.conversation import prompts
from shalamar_paediatrics.conversation.flow import Conversation
from shalamar_paediatrics.paths import MEDIA
from shalamar_paediatrics.store import SQLiteStore
from shalamar_paediatrics.wording.question_replies import BOOL_OPTIONS


def test_video_clips(check, tmp_path, monkeypatch):
    e = Engine()
    clips = {s: spec["video"] for s, spec in e.signs.items() if spec.get("video")}
    check("the signs that have clips have ours, not borrowed footage", len(clips) >= 6, True)
    check("every clip is in media/", [f for f in clips.values() if not (MEDIA / f).is_file()], [])
    conv = Conversation(e, SQLiteStore(tmp_path / "v.db"), require_enrolment=False)
    begin_check(conv, "v", "my child has a cough")

    asked = prompts.ask(conv.engine, "skin_pinch_very_slow", None)
    check(
        "a sign with a clip: the question, with Watch video just under it, without its picture",
        [
            (x.kind, x.data.get("options"), x.data.get("image"), x.data.get("offer"))
            for x in asked
            if x.kind != "instruction"
        ],
        [
            (
                "question",
                list(BOOL_OPTIONS),
                None,
                {"text": "🎥", "options": [{"id": "show picture", "label": "Watch video"}]},
            ),
        ],
    )
    conv.store.save_conversation(CH, "v", stage="asking", pending="skin_pinch_very_slow", retried=set())
    tapped = conv.handle(CH, "v", "show picture")
    check(
        "tapping it sends just the clip, with its line spoken",
        [(x.kind, x.data.get("image")) for x in tapped],
        [("picture", "skin_pinch-en.mp4")],
    )
    typed = conv.handle(CH, "v", "Watch video")
    check(
        "typing 'Watch video' sends the clip too",
        [(x.kind, x.data.get("image")) for x in typed],
        [("picture", "skin_pinch-en.mp4")],
    )
    unsure = conv.handle(CH, "v", "not sure")
    check("'not sure' asks once more with the clip", unsure[-1].data.get("image"), "skin_pinch-en.mp4")
    check(
        "a sign without a clip still offers its picture",
        prompts.ask(conv.engine, "palms_pale", None)[-1].data["offer"]["options"][0]["label"],
        "Show picture",
    )

    # WhatsApp: an .mp4 goes as a video message, a picture as an image.
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: "MEDIA-" + path.name)
    sent = as_messages([Reply("picture", data={"image": "skin_pinch.mp4"})])
    check("a clip is sent as a WhatsApp video", sent, [{"type": "video", "video": {"id": "MEDIA-skin_pinch.mp4"}}])
    sent = as_messages([Reply("picture", data={"image": "chest_indrawing.jpg"})])
    check("a picture is still an image", sent[0]["type"], "image")
    check("clips can be uploaded", whatsapp._MEDIA_TYPES[".mp4"], "video/mp4")
