"""Visual aids ride along with a question; they never replace it.

Pictures so a parent can see what they are being asked
to look for. The rule that matters is the failure case: if the picture
is missing, wrong-format, or the upload fails, the parent must still get
the question. An aid that takes the question with it when it breaks is
worse than no aid.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from shalamar import whatsapp
from shalamar.conversation import Reply


def kinds(messages):
    return [m["type"] for m in messages]


def test_media(check):

    real = whatsapp.media_id
    q = Reply(
        "question",
        "Does the skin below the ribs pull in?",
        {"options": [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}], "image": "x.png"},
    )
    plain = Reply("question", "How many breaths?", {"image": "x.png"})
    none = Reply("question", "Any fever?", {"options": [{"id": "yes", "label": "Yes"}]})

    whatsapp.media_id = lambda name: "MEDIA-1"
    check("image precedes a button question", kinds(whatsapp.as_messages([q])), ["image", "interactive"])
    check("image precedes a plain question", kinds(whatsapp.as_messages([plain])), ["image", "text"])
    check("the id is the uploaded one", whatsapp.as_messages([q])[0]["image"]["id"], "MEDIA-1")

    # The case that matters.
    whatsapp.media_id = lambda name: None
    check("upload failure still sends the question", kinds(whatsapp.as_messages([q])), ["interactive"])
    check(
        "upload failure keeps the wording",
        whatsapp.as_messages([q])[0]["interactive"]["body"]["text"],
        "Does the skin below the ribs pull in?",
    )

    whatsapp.media_id = lambda name: "MEDIA-1"
    check("a question with no image is unchanged", kinds(whatsapp.as_messages([none])), ["interactive"])

    # Read aloud, for a parent who cannot read (media/README.md). WhatsApp shows OGG/Opus
    # as a voice note; the same slot carries it, so the question still goes out if it fails.
    spoken = Reply("question", "Any fever?", {"options": [{"id": "yes", "label": "Yes"}], "image": "q.ogg"})
    clip = Reply("question", "How fast is the breathing?", {"image": "c.mp4"})
    check("a recording precedes its question", kinds(whatsapp.as_messages([spoken])), ["audio", "interactive"])
    check("it is sent as audio, not as a file", whatsapp.as_messages([spoken])[0]["audio"]["id"], "MEDIA-1")
    check("a clip is still a video", kinds(whatsapp.as_messages([clip])), ["video", "text"])
    whatsapp.media_id = lambda name: None
    check("a failed recording still sends the question", kinds(whatsapp.as_messages([spoken])), ["interactive"])
    whatsapp.media_id = real
    check("a sound file WhatsApp cannot show as a voice note is refused", whatsapp.media_id("x.mp3"), None)

    # Nothing is uploaded that is not a real image file sitting in media/.
    check("missing file uploads nothing", whatsapp.media_id("nope.png"), None)
    check("a non-image extension is refused", whatsapp.media_id("README.md"), None)
    check("path traversal is refused", whatsapp.media_id("../knowledge/imci_rules.yaml"), None)

    # Every image named in the rulebook must actually be present, or a
    # parent silently loses an aid someone believed was there.
    import yaml

    rules = yaml.safe_load((ROOT / "knowledge" / "imci_rules.yaml").read_text(encoding="utf-8"))
    missing = [
        s.get("image")
        for s in rules["signs"].values()
        if s.get("image") and not (ROOT / "media" / s["image"]).is_file()
    ]
    check("every image named in the rulebook exists", missing, [])
