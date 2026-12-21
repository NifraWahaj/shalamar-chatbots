"""DiaCare patient API: profile, blood sugar log, medicine reminders.

Access control: setting up a profile (or opening the demo record) returns an
access token. The web app keeps it on the device and sends it as
"Authorization: Bearer <token>". Every /api/me/* route resolves the token to
one patient and reads or writes only that patient's rows. The database stores
only a SHA-256 of each token.

None of these routes touch the triage engine or the chat sessions.
"""

import os
import re
from datetime import timedelta, timezone, datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse

from .. import config
from ..patient import validation as V
from ..patient.reminders import ReminderScheduler
from ..patient.store import Conflict, NotFound, PatientStore

REPO_ROOT = Path(__file__).resolve().parents[3]

router = APIRouter(prefix="/api")


class _State:
    store: Optional[PatientStore] = None
    scheduler: Optional[ReminderScheduler] = None


state = _State()


def get_store() -> PatientStore:
    if state.store is None:
        path = os.getenv("DIACARE_DB") or str(REPO_ROOT / config.DIACARE_DB_DEFAULT)
        state.store = PatientStore(path)
        if config.DEMO_PATIENT_ENABLED:
            state.store.ensure_demo()
    return state.store


def get_scheduler() -> ReminderScheduler:
    if state.scheduler is None or state.scheduler.store is not get_store():
        state.scheduler = ReminderScheduler(get_store())
    return state.scheduler


def _token(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_patient(authorization: Optional[str] = Header(None)):
    p = get_store().patient_for_token(_token(authorization))
    if p is None:
        raise HTTPException(status_code=401, detail="Please set up or open your profile first.")
    return p


def _invalid(e: V.ValidationError):
    return JSONResponse(status_code=422, content={"code": e.code, "errors": e.errors,
                                                  "message": "Please check the highlighted fields."})


def _conflict(e: Conflict):
    return JSONResponse(status_code=409, content={"code": "conflict", "message": e.message,
                                                  "errors": {e.field: e.message} if e.field else {}})


def _not_found(what: str):
    return JSONResponse(status_code=404, content={"code": "not_found", "message": f"This {what} was not found."})


# ============================================================================ app config

@router.get("/app-config")
def app_config():
    return {
        "timezone": config.REMINDER_TIMEZONE,
        "today": V.now_pk().date().isoformat(),
        "demo_enabled": config.DEMO_PATIENT_ENABLED,
        "genders": list(V.GENDERS),
        "glucose": {"units": list(V.UNITS), "default_unit": "mg/dL",
                    "categories": [{"id": c, "label": label} for c, label in V.CATEGORIES],
                    "limits": V.glucose_limits(),
                    # None unless the clinical team has approved a target band (config.py)
                    "target_band": config.GLUCOSE_TARGET_BAND},
        "medicines": {"frequencies": [{"id": f, "label": label, "times": n} for f, label, n in V.FREQUENCIES],
                      "meal_relations": [{"id": m, "label": label} for m, label in V.MEAL_RELATIONS],
                      "label_suggestions": V.TIME_LABEL_SUGGESTIONS,
                      "custom_max_times": config.REMINDER_CUSTOM_MAX_TIMES},
    }


# ============================================================================ profile

def _me(p) -> dict:
    return {"profile": PatientStore.profile_dict(p)}


@router.post("/profile")
def register(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Set up a profile. With a valid token for an existing profile this is an update (no duplicate)."""
    store = get_store()
    existing = store.patient_for_token(_token(authorization))
    try:
        clean = V.validate_profile(payload)
        if existing is not None:
            return _me(store.update_profile(existing["id"], clean))
        patient, token = store.register(clean)
    except V.ValidationError as e:
        return _invalid(e)
    except Conflict as e:
        return _conflict(e)
    return JSONResponse(status_code=201, content={"token": token, **_me(patient)})


@router.get("/me")
def me(p=Depends(current_patient)):
    return _me(p)


@router.put("/me")
def update_me(payload: dict = Body(...), p=Depends(current_patient)):
    try:
        return _me(get_store().update_profile(p["id"], V.validate_profile(payload)))
    except V.ValidationError as e:
        return _invalid(e)
    except Conflict as e:
        return _conflict(e)


@router.post("/me/logout")
def logout(authorization: Optional[str] = Header(None), p=Depends(current_patient)):
    get_store().revoke_token(_token(authorization))
    return {"ok": True}


@router.post("/demo/session")
def demo_session():
    """Prototype: open the fictional demo hospital record on this device."""
    if not config.DEMO_PATIENT_ENABLED:
        raise HTTPException(status_code=404, detail="not found")
    store = get_store()
    pid = store.ensure_demo()
    return {"token": store.create_token(pid), **_me(store.patient(pid))}


# ============================================================================ blood sugar

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@router.get("/me/readings")
def list_readings(date_from: Optional[str] = Query(None, alias="from"), date_to: Optional[str] = Query(None, alias="to"),
                  category: Optional[str] = None, p=Depends(current_patient)):
    for v in (date_from, date_to):
        if v and not _DATE.match(v):
            return JSONResponse(status_code=422, content={"code": "invalid", "message": "Please choose valid dates."})
    if date_from and date_to and date_from > date_to:
        return JSONResponse(status_code=422, content={"code": "invalid",
                                                      "message": "The start date must be before the end date."})
    cats = [c for c in (category or "").split(",") if c]
    if any(c not in V.CATEGORY_IDS for c in cats):
        return JSONResponse(status_code=422, content={"code": "invalid", "message": "Unknown reading category."})
    return {"readings": get_store().list_readings(p["id"], date_from, date_to, cats or None)}


def _reading_errors(fn):
    try:
        return fn()
    except V.ValidationError as e:
        return _invalid(e)
    except V.NeedsConfirmation as e:
        return JSONResponse(status_code=422, content={"code": "needs_confirmation", "field": e.field,
                                                      "message": e.message})
    except Conflict as e:
        return _conflict(e)
    except NotFound:
        return _not_found("reading")


@router.post("/me/readings")
def add_reading(payload: dict = Body(...), p=Depends(current_patient)):
    def go():
        reading, created = get_store().add_reading(p["id"], V.validate_reading(payload))
        return JSONResponse(status_code=201 if created else 200, content={"reading": reading, "created": created})
    return _reading_errors(go)


@router.put("/me/readings/{reading_id}")
def edit_reading(reading_id: int, payload: dict = Body(...), p=Depends(current_patient)):
    return _reading_errors(lambda: {"reading": get_store().update_reading(p["id"], reading_id,
                                                                          V.validate_reading(payload))})


@router.delete("/me/readings/{reading_id}")
def delete_reading(reading_id: int, p=Depends(current_patient)):
    return _reading_errors(lambda: get_store().delete_reading(p["id"], reading_id) or {"ok": True})


# ============================================================================ medicines

def _whatsapp_info(p) -> dict:
    # "connected": the server has a WhatsApp access token. Without one, reminders
    # are only logged (dry run), so the app must not say they go to WhatsApp.
    return {"enabled": not p["is_demo"], "connected": bool(os.getenv("WA_TOKEN")), "to": V.phone_local(p["phone"]),
            "note": "The demo record gets in-app reminders only." if p["is_demo"] else None}


def _med_errors(fn):
    try:
        return fn()
    except V.ValidationError as e:
        return _invalid(e)
    except Conflict as e:
        return _conflict(e)
    except NotFound:
        return _not_found("medicine")


@router.get("/me/medicines")
def list_medicines(p=Depends(current_patient)):
    return {"medicines": get_store().list_medicines(p["id"]), "whatsapp": _whatsapp_info(p),
            "today": V.now_pk().date().isoformat()}


@router.post("/me/medicines")
def add_medicine(payload: dict = Body(...), p=Depends(current_patient)):
    def go():
        med, created = get_store().add_medicine(p["id"], V.validate_medicine(payload))
        return JSONResponse(status_code=201 if created else 200, content={"medicine": med, "created": created})
    return _med_errors(go)


@router.put("/me/medicines/{medicine_id}")
def edit_medicine(medicine_id: int, payload: dict = Body(...), p=Depends(current_patient)):
    return _med_errors(lambda: {"medicine": get_store().update_medicine(p["id"], medicine_id,
                                                                        V.validate_medicine(payload))})


@router.post("/me/medicines/{medicine_id}/pause")
def pause_medicine(medicine_id: int, p=Depends(current_patient)):
    return _med_errors(lambda: {"medicine": get_store().set_paused(p["id"], medicine_id, True)})


@router.post("/me/medicines/{medicine_id}/resume")
def resume_medicine(medicine_id: int, p=Depends(current_patient)):
    return _med_errors(lambda: {"medicine": get_store().set_paused(p["id"], medicine_id, False)})


@router.delete("/me/medicines/{medicine_id}")
def delete_medicine(medicine_id: int, p=Depends(current_patient)):
    return _med_errors(lambda: get_store().delete_medicine(p["id"], medicine_id) or {"ok": True})


# ============================================================================ in-app reminders

@router.get("/me/reminders/due")
def due_reminders(p=Depends(current_patient)):
    """Reminders the backend scheduler sent in the last hour that the open app has not shown yet."""
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = get_store().app_reminders(p["id"], since)
    for r in items:
        r["time_12h"] = V.time_12h(r["scheduled_time"])
    return {"reminders": items}


@router.post("/me/reminders/{dispatch_id}/shown")
def reminder_shown(dispatch_id: int, p=Depends(current_patient)):
    try:
        get_store().mark_app_shown(p["id"], dispatch_id)
    except NotFound:
        return _not_found("reminder")
    return {"ok": True}
