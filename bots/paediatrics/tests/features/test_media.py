"""Visual aids ride along with a question; they never replace it.

Pictures so a parent can see what they are being asked
to look for. The rule that matters is the failure case: if the picture
is missing, wrong-format, or the upload fails, the parent must still get
the question. An aid that takes the question with it when it breaks is
worse than no aid.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # the project folder

from helpers import as_messages

from shalamar import reply_items, whatsapp
from shalamar_paediatrics.conversation import Reply
from shalamar_paediatrics.paths import KNOWLEDGE, MEDIA


def kinds(messages):
    return [m["type"] for m in messages]


def test_media(check, tmp_path, monkeypatch):
    for name in ("x.png", "q.ogg", "c.mp4"):
        (tmp_path / name).write_bytes(b"media")
    monkeypatch.setattr(reply_items.media, "folders", lambda: [tmp_path])
    q = Reply(
        "question",
        "Does the skin below the ribs pull in?",
        {"options": [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}], "image": "x.png"},
    )
    plain = Reply("question", "How many breaths?", {"image": "x.png"})
    none = Reply("question", "Any fever?", {"options": [{"id": "yes", "label": "Yes"}]})

    monkeypatch.setattr(whatsapp, "upload_file", lambda path: "MEDIA-1")
    check("image precedes a button question", kinds(as_messages([q])), ["image", "interactive"])
    check("image precedes a plain question", kinds(as_messages([plain])), ["image", "text"])
    check("the id is the uploaded one", as_messages([q])[0]["image"]["id"], "MEDIA-1")

    # The case that matters.
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: None)
    check("upload failure still sends the question", kinds(as_messages([q])), ["interactive"])
    check(
        "upload failure keeps the wording",
        as_messages([q])[0]["interactive"]["body"]["text"],
        "Does the skin below the ribs pull in?",
    )
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: "MEDIA-1")
    gone = Reply("question", "Any fever?", {"options": [{"id": "yes", "label": "Yes"}], "image": "gone.png"})
    check("a picture that is not there: the question alone", kinds(as_messages([gone])), ["interactive"])
    check("a question with no image is unchanged", kinds(as_messages([none])), ["interactive"])

    # Read aloud, for a parent who cannot read (media/README.md). WhatsApp shows OGG/Opus
    # as a voice note; the same slot carries it, so the question still goes out if it fails.
    spoken = Reply("question", "Any fever?", {"options": [{"id": "yes", "label": "Yes"}], "image": "q.ogg"})
    clip = Reply("question", "How fast is the breathing?", {"image": "c.mp4"})
    check("a recording precedes its question", kinds(as_messages([spoken])), ["audio", "interactive"])
    check("it is sent as audio, not as a file", as_messages([spoken])[0]["audio"]["id"], "MEDIA-1")
    check("a clip is still a video", kinds(as_messages([clip])), ["video", "text"])
    monkeypatch.setattr(whatsapp, "upload_file", lambda path: None)
    check("a failed recording still sends the question", kinds(as_messages([spoken])), ["interactive"])
    monkeypatch.undo()

    # Nothing is uploaded that is not a real picture, clip or voice note inside the project.
    media = MEDIA
    check("a sound file WhatsApp cannot show as a voice note is refused", whatsapp.upload_file(media / "x.mp3"), None)
    check("missing file uploads nothing", whatsapp.upload_file(media / "nope.png"), None)
    check("a non-image extension is refused", whatsapp.upload_file(media / "README.md"), None)
    check("a file outside the project is refused", whatsapp.upload_file(Path("/etc/hosts")), None)
    from shalamar.media import media_path

    check(
        "a name cannot reach outside media/",
        media_path("../knowledge/imci_rules.yaml", media),
        media / "imci_rules.yaml",
    )

    # Every image named in the rulebook must actually be present, or a
    # parent silently loses an aid someone believed was there.
    import yaml

    rules = yaml.safe_load((KNOWLEDGE / "imci_rules.yaml").read_text(encoding="utf-8"))
    missing = [s.get("image") for s in rules["signs"].values() if s.get("image") and not (MEDIA / s["image"]).is_file()]
    check("every image named in the rulebook exists", missing, [])
