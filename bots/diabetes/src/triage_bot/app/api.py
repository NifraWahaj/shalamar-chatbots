"""FastAPI app.

Patient-facing:
  GET  /             browser chat (WhatsApp-like), no internal information
  POST /chat         one chat turn for the browser UI
  GET  /webhook      WhatsApp verification handshake
  POST /webhook      WhatsApp messages
  GET  /banner       prototype / not-approved banner text
  GET  /audio/{id}.ogg  Urdu voice note, OGG/Opus mono (the WhatsApp voice-note format)
  GET  /audio/{id}.mp3  the same note as MP3, for browsers without Ogg/Opus playback
  GET  /media/{name}   glucometer tutorial video, its poster and Urdu subtitles
  GET  /static/...     DiaCare web app assets (styles, script, Shalamar logo)
  /api/...           DiaCare profile, blood sugar log and medicine reminders
                     (app/patient_api.py; never touches the triage)

Developer-facing (kept separate from the patient UI):
  GET  /dev          audit viewer: state, rules, question selection, decision
  GET  /rules        approved clinical rules reference view (/rules#<rule id>)
  GET  /api/rules    the same as JSON
  GET  /audit        list of sessions
  GET  /audit/{id}   full per-turn audit log for one conversation
  GET  /health       status and protocol metadata

Run:  uvicorn triage_bot.app.api:app --app-dir src --port 8000
"""

import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import config, help_video
from ..orchestrator import Orchestrator, UserInput
from ..questions.definitions import QUESTIONS_BY_ID
from ..responses.renderer import question_payload
from ..responses import templates as T
from ..speech.audio import default_store
from . import patient_api, whatsapp

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@asynccontextmanager
async def lifespan(_app):
    """Start the medicine reminder scheduler with the server (DIACARE_SCHEDULER=0 turns it off)."""
    scheduler = None
    if os.getenv("DIACARE_SCHEDULER", "1").lower() not in ("0", "false", "no", "off"):
        logging.getLogger("diacare.reminders").setLevel(logging.INFO)
        scheduler = patient_api.get_scheduler()
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.stop()


app = FastAPI(title="Diabetes triage chatbot", version="3.0.0", lifespan=lifespan)
app.include_router(patient_api.router)
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

# Urdu voice notes (accessibility): pre-rendered files in audio/, Piper for new
# sentences when the voice model is installed. Off -> replies carry no audio.
voice_store = default_store() if config.URDU_VOICE_NOTES else None

# TRIAGE_DB=triage.db turns on local persistence; unset keeps the in-memory store
_db_path = os.getenv("TRIAGE_DB", "")
if _db_path:
    from ..db.store import SqliteSessionStore
    orchestrator = Orchestrator(store=SqliteSessionStore(_db_path), voice=voice_store)
else:
    orchestrator = Orchestrator(voice=voice_store)


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    text: Optional[str] = None
    question_id: Optional[str] = None
    option_ids: List[str] = Field(default_factory=list)
    other_text: Optional[str] = None


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/dev")
def dev():
    return FileResponse(WEB_DIR / "dev.html")


@app.get("/rules")
def rules_page():
    """In-app reference view of the approved clinical rules (each rule has an anchor: /rules#B3)."""
    return FileResponse(WEB_DIR / "rules.html")


@app.get("/api/rules")
def rules_data():
    """The approved spreadsheet (rules, tier definitions, references) and the engine rules implementing each."""
    from ..rules.approved import reference_document
    return reference_document()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "protocol": config.PROTOCOL_NAME,
        "protocol_version": config.PROTOCOL_VERSION,
        "rules_clinician_approved": config.RULES_CLINICIAN_APPROVED,
        "rules_approved_by": config.RULES_APPROVED_BY,
        "approved_for_patient_use": config.APPROVED_FOR_PATIENT_USE,
        "nlu_mode": orchestrator.nlu.mode,
        "urdu_voice": None if voice_store is None else {
            "voice": voice_store.manifest.get("voice", {}).get("name"),
            "piper_model_loaded": voice_store.engine is not None,
            "prerendered_sentences": len(voice_store.manifest["segments"]),
            "voice_notes": len(voice_store.manifest["notes"]),
        },
    }


@app.get("/banner")
def banner():
    return {"banner": T.BANNER, "approved_for_patient_use": config.APPROVED_FOR_PATIENT_USE}


@app.get("/audio/{name}")
def audio(name: str):
    """A voice note by content id. Immutable (the id is a hash of the voice and the words)."""
    stem, _, ext = name.partition(".")
    path = voice_store.path(stem, ext) if voice_store is not None else None
    if path is None:
        raise HTTPException(status_code=404, detail="no such voice note")
    return FileResponse(path, media_type="audio/ogg" if ext == "ogg" else "audio/mpeg",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/media/{name}")
def media(name: str):
    """The optional glucometer tutorial (fixed list of files; nothing else is served)."""
    path = help_video.path(name)
    if path is None:
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(path, media_type=help_video.FILES[name], headers={"Cache-Control": "public, max-age=86400"})


@app.post("/chat")
def chat(req: ChatRequest):
    sid = req.session_id or f"web-{uuid.uuid4().hex[:12]}"
    reply = orchestrator.handle(sid, UserInput(text=req.text, question_id=req.question_id,
                                               option_ids=req.option_ids, other_text=req.other_text))
    return reply


@app.get("/webhook")
def webhook_verify(mode: str = Query(None, alias="hub.mode"),
                   token: str = Query(None, alias="hub.verify_token"),
                   challenge: str = Query(None, alias="hub.challenge")):
    if mode == "subscribe" and token == whatsapp.verify_token():
        return PlainTextResponse(challenge or "")
    raise HTTPException(status_code=403, detail="verification failed")


@app.post("/webhook")
async def webhook(request: Request):
    body = await request.body()
    if not whatsapp.signature_ok(body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="bad signature")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid json")
    # delivery receipts for medicine reminders (status callbacks are not patient messages)
    for message_id, status, error in whatsapp.parse_statuses(payload):
        try:
            patient_api.get_scheduler().record_status(message_id, status, error)
        except Exception as e:  # a receipt must never break the webhook
            print(f"[webhook] status not recorded: {type(e).__name__}: {e}")
    handled = 0
    for wa_id, inp in whatsapp.parse_messages(payload):
        reply = orchestrator.handle(wa_id, inp)
        whatsapp.deliver(wa_id, reply, voice_store)
        handled += 1
    # always 200 so WhatsApp does not retry status-only callbacks
    return {"status": "ok", "handled": handled}


@app.get("/history/{session_id}")
def history(session_id: str):
    """Replay a stored conversation so the web UI can resume it after a reload."""
    store = orchestrator.store
    if not hasattr(store, "transcript"):
        return JSONResponse(status_code=404, content={"detail": "persistence is not enabled"})
    s = store.get(session_id)
    if s is None:
        return JSONResponse(status_code=404, content={"detail": "no such session"})
    pending = None
    if s.pending:
        q = QUESTIONS_BY_ID.get(s.pending.question_id)
        if q:
            pending = question_payload(q, s.state, s.pending.clarification)
    return {"session_id": session_id, "messages": store.transcript(session_id),
            "pending_question": pending, "decision_made": s.last_decision is not None}


@app.get("/audit")
def audit_list():
    store = orchestrator.store
    if hasattr(store, "summary"):
        return {"sessions": [
            {"session_id": r["session_key"], "turns": r["turn_count"], "updated": r["updated_at"],
             "channel": r["channel"],
             "decision": json.loads(r["last_decision_json"]) if r["last_decision_json"] else None}
            for r in store.summary()
        ]}
    return {"sessions": [
        {"session_id": s.session_id, "turns": s.turn, "updated": s.updated,
         "decision": s.last_decision} for s in orchestrator.store.list()
    ]}


@app.get("/audit/{wa_id}")
def audit(wa_id: str):
    s = orchestrator.store.get(wa_id)
    if s is None:
        return JSONResponse(status_code=404, content={"detail": "no such session"})
    return {
        "session_id": s.session_id,
        "protocol_version": config.PROTOCOL_VERSION,
        "approved_for_patient_use": config.APPROVED_FOR_PATIENT_USE,
        "current_state": s.state.snapshot(),
        "glucose_reading": s.state.glucose.to_dict() if s.state.glucose else None,
        "state_history": [c.to_dict() for c in s.state.history],
        "question_history": s.history.to_dict(),
        "pending_question": s.pending.__dict__ if s.pending else None,
        "last_decision": s.last_decision,
        "turns": s.audit,
    }
