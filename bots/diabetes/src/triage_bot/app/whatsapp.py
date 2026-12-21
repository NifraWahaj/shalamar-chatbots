"""WhatsApp Cloud API adapter: transport only, no triage logic.

Environment:
  WA_VERIFY_TOKEN      webhook verification token (default "dev-verify-token")
  WA_APP_SECRET        checks X-Hub-Signature-256; unset = check skipped (dev only)
  WA_TOKEN             access token for sending; unset = dry run (printed)
  WA_PHONE_NUMBER_ID   sender phone number id
  WA_GRAPH_VERSION     default v20.0
  WA_URDU_VOICE_NOTES  "0" turns the Urdu voice notes off (default on)

Questions are sent as plain text with numbered options ("reply 1, 3"),
which works on every WhatsApp client and avoids the 3-button / 10-row limits
of interactive messages. Interactive replies are still accepted if a client
sends them: the reply id is read as "<question_id>:<option_id>".

Urdu voice notes (accessibility)
  Checked against the Cloud API documentation (audio messages, media upload,
  interactive messages), not assumed from the web demo:
  - there is no audio playback button inside a text or interactive message:
    interactive headers take text, image, video or document only, and audio
    messages take no caption
  - so each Urdu recording is sent as a SEPARATE native voice message right
    after the text it reads: type "audio" with "voice": true, which needs an
    Ogg file with the Opus codec, mono (speech/audio.py makes exactly that).
    Other formats are delivered as a plain audio file instead
  - files are uploaded once to /{phone-number-id}/media (max 16 MB) and the
    media id is reused; uploaded media is kept by WhatsApp for 30 days, so the
    id is re-uploaded after 29
  - WhatsApp does not guarantee delivery order between separate messages, so
    each message is sent only after the previous request has returned
"""

import hashlib
import hmac
import os
import threading
import time
from typing import List, Optional

import httpx

from .. import help_video
from ..orchestrator import UserInput
from ..responses.renderer import question_as_text


def verify_token() -> str:
    return os.getenv("WA_VERIFY_TOKEN", "dev-verify-token")


def signature_ok(body: bytes, header: Optional[str]) -> bool:
    secret = os.getenv("WA_APP_SECRET", "")
    if not secret:
        return True  # dev mode: no secret configured
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


def parse_messages(payload: dict) -> List[tuple]:
    """Return [(wa_id, UserInput)] for every patient message in a webhook payload."""
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            for m in value.get("messages", []) or []:
                wa_id = m.get("from")
                if not wa_id:
                    continue
                mid = m.get("id")
                mtype = m.get("type")
                inp = None
                if mtype == "text":
                    inp = UserInput(text=(m.get("text") or {}).get("body", ""), message_id=mid)
                elif mtype == "interactive":
                    inter = m.get("interactive") or {}
                    reply = inter.get("button_reply") or inter.get("list_reply") or {}
                    inp = _from_reply_id(reply.get("id", ""), reply.get("title", ""), mid)
                elif mtype == "button":
                    btn = m.get("button") or {}
                    inp = _from_reply_id(btn.get("payload", ""), btn.get("text", ""), mid)
                else:
                    # images, audio etc. are not interpreted; an empty turn re-asks the question
                    inp = UserInput(text="", message_id=mid)
                out.append((wa_id, inp))
    return out


def _from_reply_id(reply_id: str, title: str, mid: Optional[str]) -> UserInput:
    if ":" in reply_id:
        qid, oid = reply_id.split(":", 1)
        return UserInput(question_id=qid, option_ids=[oid], message_id=mid)
    return UserInput(text=title or reply_id, message_id=mid)


def outgoing_texts(reply: dict) -> List[str]:
    texts = list(reply.get("messages", []))
    if reply.get("question"):
        texts.append(question_as_text(reply["question"]))
    return texts


def send_text(to: str, body: str) -> dict:
    token = os.getenv("WA_TOKEN", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    if not token or not phone_id:
        print(f"[whatsapp dry-run] to={to}: {body}")
        return {"dry_run": True}
    version = os.getenv("WA_GRAPH_VERSION", "v20.0")
    r = httpx.post(
        f"https://graph.facebook.com/{version}/{phone_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
        json={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body}},
        timeout=10,
    )
    return {"status": r.status_code}


# --- medicine reminders (DiaCare) -------------------------------------------------------
# WhatsApp only lets a business start a conversation with an approved message
# template. Outside the 24-hour window after the patient's last message, a
# plain text reminder is rejected. Set WA_REMINDER_TEMPLATE to the name of an
# approved template whose body has three parameters: {{1}} medicine name,
# {{2}} dose, {{3}} time (and WA_REMINDER_TEMPLATE_LANG, default "en").
# Without it, reminders are sent as text (works inside the 24-hour window).

def reminder_payload(to: str, text: str, params: dict) -> dict:
    template = os.getenv("WA_REMINDER_TEMPLATE", "")
    if template:
        return {"messaging_product": "whatsapp", "to": to, "type": "template",
                "template": {"name": template,
                             "language": {"code": os.getenv("WA_REMINDER_TEMPLATE_LANG", "en")},
                             "components": [{"type": "body", "parameters": [
                                 {"type": "text", "text": str(params.get(k, ""))} for k in ("name", "dose", "time")]}]}}
    return {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}


def send_reminder(to: str, text: str, params: dict) -> dict:
    """Send one reminder. {"ok", "status", "message_id", "error"}.

    "sent" only means the Cloud API accepted the message. Delivery is confirmed
    later by a status webhook (parse_statuses), never assumed here.
    """
    token = os.getenv("WA_TOKEN", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    if not token or not phone_id:
        print(f"[whatsapp dry-run] to={to}: reminder: {text!r}")
        return {"ok": True, "status": "dry_run", "message_id": None}
    version = os.getenv("WA_GRAPH_VERSION", "v20.0")
    r = httpx.post(f"https://graph.facebook.com/{version}/{phone_id}/messages",
                   headers={"Authorization": f"Bearer {token}"}, json=reminder_payload(to, text, params), timeout=10)
    if 200 <= r.status_code < 300:
        try:
            mid = (r.json().get("messages") or [{}])[0].get("id")
        except Exception:
            mid = None
        return {"ok": True, "status": "sent", "message_id": mid}
    try:
        err = r.json().get("error", {})
        detail = f"{err.get('code')}: {err.get('message')}"
    except Exception:
        detail = r.text[:200]
    return {"ok": False, "error": f"HTTP {r.status_code} {detail}"}


def parse_statuses(payload: dict) -> List[tuple]:
    """[(message_id, status, error or None)] from the status callbacks in a webhook payload."""
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            for st in (change.get("value", {}) or {}).get("statuses", []) or []:
                errs = st.get("errors") or []
                err = "; ".join(f"{e.get('code')}: {e.get('title') or e.get('message')}" for e in errs) or None
                out.append((st.get("id"), st.get("status"), err))
    return out


# --- Urdu voice notes ----------------------------------------------------------------

MEDIA_TTL_SECONDS = 29 * 24 * 3600   # WhatsApp keeps uploaded media for 30 days
MAX_AUDIO_BYTES = 16 * 1024 * 1024    # Cloud API limit for audio
_media_cache: dict = {}               # (phone number id, note id) -> (media id, uploaded at)
_media_lock = threading.Lock()


def voice_notes_enabled() -> bool:
    return os.getenv("WA_URDU_VOICE_NOTES", "1").lower() not in ("0", "false", "no", "off")


def outgoing(reply: dict) -> List[dict]:
    """The turn as ordered WhatsApp messages: each text, then its Urdu voice note (if any)."""
    items = []
    audio = reply.get("audio") or []
    for i, text in enumerate(reply.get("messages", [])):
        items.append({"type": "text", "body": text})
        note = audio[i] if i < len(audio) else None
        if note and note.get("id"):
            items.append({"type": "voice", "note": note})
    if reply.get("video"):  # the glucometer tutorial, asked for with "VIDEO"
        items.append({"type": "video", "video": reply["video"]})
    if reply.get("question"):
        items.append({"type": "text", "body": question_as_text(reply["question"])})
        note = reply.get("question_audio")
        if note and note.get("id"):
            items.append({"type": "voice", "note": note})
    return items


def deliver(to: str, reply: dict, store=None) -> List[dict]:
    """Send one turn in order. Voice notes never block or replace the text messages."""
    results = []
    for item in outgoing(reply):
        if item["type"] == "text":
            results.append(send_text(to, item["body"]))
        elif item["type"] == "video":
            try:
                results.append(send_video(to, item["video"]))
            except Exception as e:  # the question is still sent after a failed video
                print(f"[whatsapp] video not sent: {e}")
                results.append({"error": str(e)})
        elif store is not None and voice_notes_enabled():
            try:
                results.append(send_voice(to, item["note"], store))
            except Exception as e:  # a failed voice note must not stop the conversation
                print(f"[whatsapp] voice note {item['note'].get('id')} not sent: {e}")
                results.append({"error": str(e)})
    return results


def voice_payload(to: str, media_id: str) -> dict:
    """A native WhatsApp voice message (microphone icon, playback speed, transcript)."""
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
            "type": "audio", "audio": {"id": media_id, "voice": True}}


def upload_media(path, phone_id: str, token: str, mime: str = "audio/ogg") -> str:
    data = open(path, "rb").read()
    if len(data) > MAX_AUDIO_BYTES:  # 16 MB is also the video limit
        raise ValueError(f"file too large for WhatsApp: {len(data)} bytes")
    version = os.getenv("WA_GRAPH_VERSION", "v20.0")
    r = httpx.post(
        f"https://graph.facebook.com/{version}/{phone_id}/media",
        headers={"Authorization": f"Bearer {token}"},
        data={"messaging_product": "whatsapp", "type": mime},
        files={"file": (os.path.basename(str(path)), data, mime)},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["id"]


def _media_id(note_id: str, path, phone_id: str, token: str, mime: str = "audio/ogg") -> str:
    key = (phone_id, note_id)
    with _media_lock:
        hit = _media_cache.get(key)
        if hit and time.time() - hit[1] < MEDIA_TTL_SECONDS:
            return hit[0]
    media_id = upload_media(path, phone_id, token, mime)
    with _media_lock:
        _media_cache[key] = (media_id, time.time())
    return media_id


def send_voice(to: str, note: dict, store) -> dict:
    path = store.path(note["id"], "ogg")
    if path is None:
        raise FileNotFoundError(f"voice note {note['id']} is not on disk")
    token = os.getenv("WA_TOKEN", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    if not token or not phone_id:
        print(f"[whatsapp dry-run] to={to}: voice note {note['id']}.ogg ({note.get('duration')} s, "
              f"Ogg/Opus mono, voice=true)")
        return {"dry_run": True, "voice": note["id"]}
    payload = voice_payload(to, _media_id(note["id"], path, phone_id, token))
    version = os.getenv("WA_GRAPH_VERSION", "v20.0")
    r = httpx.post(f"https://graph.facebook.com/{version}/{phone_id}/messages",
                   headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=10)
    return {"status": r.status_code, "voice": note["id"]}


# --- glucometer tutorial video ------------------------------------------------------
# WhatsApp video messages: MP4 with H.264 (no B-frames for Android clients) and AAC
# (one audio stream or none), max 16 MB, caption up to 1024 characters.

def video_payload(to: str, media_id: str, caption: str) -> dict:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
            "type": "video", "video": {"id": media_id, "caption": caption[:1024]}}


def send_video(to: str, video: dict) -> dict:
    path = help_video.path(video["file"])
    if path is None:
        raise FileNotFoundError(f"{video['file']} is not available")
    token = os.getenv("WA_TOKEN", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    if not token or not phone_id:
        print(f"[whatsapp dry-run] to={to}: video {video['file']} ({video.get('duration')} s, H.264 MP4) "
              f"caption={video['wa_caption']!r}")
        return {"dry_run": True, "video": video["file"]}
    key = "video:" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]  # re-upload if the file changes
    payload = video_payload(to, _media_id(key, path, phone_id, token, "video/mp4"), video["wa_caption"])
    version = os.getenv("WA_GRAPH_VERSION", "v20.0")
    r = httpx.post(f"https://graph.facebook.com/{version}/{phone_id}/messages",
                   headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=10)
    return {"status": r.status_code, "video": video["file"]}
