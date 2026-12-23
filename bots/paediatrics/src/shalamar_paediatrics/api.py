"""
The paediatric chatbot's own staff routes, at the addresses the staff pages have always used
(/api/v2, Nifra's choice for step 6): its children in the Patient Registry, its case tools (the IMNCI
chart and help, bringing a check-in forward, moving a check, clinician triage, medicine) and its
de-identified case data. The platform mounts them (`PaediatricBot.staff_api`) with its own
sign-in, permissions and refusals (src/shalamar/api_v2.py).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import Response as RawResponse

from shalamar import accounts, auth, programmes, registering
from shalamar.api_models import Ok, PhoneIn
from shalamar.api_v2 import (
    COOKIE,
    DUPLICATE,
    NO_CASE,
    REFUSED,
    SIGNED_IN,
    AuditExporter,
    Case,
    CaseActor,
    CaseMover,
    CaseReader,
    Prescriber,
    Problem,
    Registrar,
    _done,
    staff_router,
)
from shalamar_paediatrics import admin, integration_api, medicine, movecase, registration, study, study_export
from shalamar_paediatrics import models as pm
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.engine import Engine as RulesEngine
from shalamar_paediatrics.paths import KNOWLEDGE
from shalamar_paediatrics.store import PaediatricStore

router = staff_router()


def _engine(request: Request) -> RulesEngine:
    """The chatbot's own rules (bots/paediatrics/src/shalamar_paediatrics/engine.py)."""
    return request.app.state.calls.bots[PROGRAMME].bot.conv.engine


def _store(request: Request) -> PaediatricStore:
    """The chatbot's own store, over the platform's (bots/paediatrics/src/shalamar_paediatrics/store/)."""
    return request.app.state.calls.bots[PROGRAMME].bot.conv.store


Engine = Annotated[RulesEngine, Depends(_engine)]
Store = Annotated[PaediatricStore, Depends(_store)]


def _paediatric(case: Case) -> str:
    """A paediatric case's own check (its tools: the path, check-ins, medicine, moving a check,
    clinician triage); another programme's case is not one (404)."""
    if case.programme != PROGRAMME:
        raise Problem(404, "No such case.")
    return case.ref


PaediatricCase = Annotated[str, Depends(_paediatric)]


# ---- its children in the patient registry -------------------------------------------------------


def _childrens(user: Registrar) -> dict:
    """Staff who use the registry and work in this programme: another's never sees its children."""
    if PROGRAMME not in programmes.of_staff(user):
        raise Problem(403, registering.NOT_YOURS["error"])
    return user


ChildRegistrar = Annotated[dict, Depends(_childrens)]


@router.post(
    "/registry/children/family", response_model=pm.Family, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def family(body: PhoneIn, user: ChildRegistrar, store: Store):
    """The family on this number, with its children. The page has opened the number first, which the
    Audit Log records (src/shalamar/api_v2.py, open_number)."""
    return _done(registration.family(store, body.phone))


@router.post(
    "/registry/families",
    response_model=pm.CodesIssued,
    status_code=status.HTTP_201_CREATED,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def register(body: pm.RegisterIn, user: ChildRegistrar, store: Store):
    if not body.parent_agreed:
        # Consent comes before anything is stored.
        raise Problem(400, "Tick that the parent has agreed before registering the family.")
    numbers = [n.model_dump() for n in body.numbers]
    out = _done(
        registration.register(
            store,
            user,
            numbers[0]["phone"],
            body.mr,
            [c.model_dump() for c in body.children],
            numbers,
            body.confirm_duplicate,
        )
    )
    store.audit("parent_agreed_at_registration", sender_id=out["phone"], detail=f"by {user['username']}")
    return out


@router.post(
    "/registry/children",
    response_model=pm.ChildAdded,
    status_code=status.HTTP_201_CREATED,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def add_child(body: pm.AddChildIn, user: ChildRegistrar, store: Store):
    return _done(registration.add_child(store, user, body.family, body.child.model_dump(), body.confirm_duplicate))


@router.patch(
    "/registry/children/{child_id}",
    response_model=Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def edit_child(child_id: str, body: pm.EditChildIn, user: ChildRegistrar, store: Store):
    """Correct a child's name, date of birth or MR number."""
    return _done(
        registration.edit_child(store, user, body.family, child_id, body.child.model_dump(), body.confirm_duplicate)
    )


@router.post(
    "/registry/children/{child_id}/code",
    response_model=pm.CodesIssued,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def new_child_code(child_id: str, body: pm.ChildIdIn, user: ChildRegistrar, store: Store):
    """A fresh 24-hour code for this child: lost, not used in time, or a new phone."""
    return _done(registration.new_child_code(store, user, body.family, child_id))


@router.post(
    "/registry/children/{child_id}/mrs", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def add_child_mr(child_id: str, body: pm.ChildMrIn, user: ChildRegistrar, store: Store):
    """Another MR number for this child."""
    return _done(registration.add_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/mrs/remove",
    response_model=Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def remove_child_mr(child_id: str, body: pm.ChildMrIn, user: ChildRegistrar, store: Store):
    return _done(registration.remove_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/link", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def link_child(child_id: str, body: pm.ChildLinkIn, user: ChildRegistrar, store: Store):
    """Mark this child as the same child as another record (a link only: nothing is merged)."""
    return _done(registration.link_child(store, user, body.family, child_id, body.same_as))


@router.post(
    "/registry/children/{child_id}/unlink", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def unlink_child(child_id: str, body: pm.ChildIdIn, user: ChildRegistrar, store: Store):
    return _done(registration.unlink_child(store, user, body.family, child_id))


# ---- its case tools --------------------------------------------------------------------------


@router.get("/flowchart", response_model=pm.Flowchart, tags=["cases"], responses=SIGNED_IN)
def flowchart(user: CaseReader, engine: Engine):
    return admin.graph(engine)


@router.get("/guideline-help", response_model=dict[str, pm.GuidelineHelp], tags=["cases"], responses=SIGNED_IN)
def guideline_help(user: CaseReader, engine: Engine):
    """For each question, where it comes from in the IMNCI booklet (the "?" beside it)."""
    return admin.guideline_help(engine)


@router.post(
    "/cases/{case_id}/checkin-now", response_model=Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def checkin_now(user: CaseActor, case_id: PaediatricCase, store: Store):
    """Bring a waiting check-in forward to now: staff checking on a family early."""
    waiting = [c for c in store.checkins_for(case_id) if c["status"] == "scheduled"]
    if not waiting:
        raise Problem(400, "No check-in is waiting for this conversation.")
    store.update_checkin(waiting[-1]["id"], due_at=auth.stamp())
    store.audit("checkin_brought_forward", detail=f"{case_id} by {user['username']}")
    return {"ok": True}


@router.post(
    "/cases/{case_id}/move",
    response_model=pm.MoveView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def move_case(user: CaseMover, case_id: PaediatricCase, body: pm.MoveIn, store: Store):
    """Put a finished check on the right child, when the wrong one was picked.

    Only within the same family, and never onto the child it is already on. The move goes
    into the Audit Log and the case shows where it came from, so a clinical record is
    corrected in the open rather than quietly rewritten.
    """
    try:
        return movecase.move(store, user, case_id, body.child_id)
    except movecase.Refused as why:
        raise HTTPException(status_code=409, detail=str(why)) from why


@router.get("/cases/{case_id}/study", response_model=pm.StudyView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE})
def study_view(user: CaseReader, case_id: PaediatricCase, store: Store):
    """The parent's own words, the chatbot's result and the doctor's own triage and findings."""
    return study.view(store, user, case_id)


@router.post(
    "/cases/{case_id}/study",
    response_model=pm.StudyView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def study_save(user: CaseReader, case_id: PaediatricCase, body: pm.DoctorFindingsIn, store: Store):
    """The doctor's own triage and what they found (doctors only: review_cases)."""
    return _done(study.save(store, user, case_id, body.colour, body.findings, body.outcome))


@router.get(
    "/cases/{case_id}/medicine", response_model=pm.MedicineView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE}
)
def medicine_view(user: CaseReader, case_id: PaediatricCase, store: Store, engine: Engine):
    return medicine.view(store, engine, user, case_id)


@router.post(
    "/cases/{case_id}/medicine",
    response_model=pm.MedicineView,
    status_code=status.HTTP_201_CREATED,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def medicine_start(user: Prescriber, case_id: PaediatricCase, body: pm.MedicineIn, store: Store, engine: Engine):
    """Reminders for a prescribed medicine (Medical Officer or PG Trainee and above). The family
    is told the medicine and its precautions at once."""
    return _done(medicine.start(store, engine, user, case_id, body.course.model_dump()))


@router.post(
    "/medicine/{course_id}/stop", response_model=pm.MedicineView, tags=["cases"], responses={**SIGNED_IN, **REFUSED}
)
def medicine_stop(course_id: str, user: Prescriber, store: Store, engine: Engine):
    """The family is told the doctor has stopped the reminders."""
    return _done(medicine.stop(store, engine, user, course_id))


# ---- its de-identified case data ---------------------------------------------------------------


@router.get(
    "/study/export.csv",
    tags=["audit"],
    response_class=RawResponse,
    responses={**SIGNED_IN, 200: {"content": {"text/csv": {}}, "description": "One row per check, de-identified."}},
)
def study_export_csv(user: AuditExporter, store: Store, engine: Engine):
    """Case data, de-identified: one row per check, study codes instead of names, no phone
    numbers or free text from families (bots/paediatrics/src/shalamar_paediatrics/study_export.py). Administrators only,
    and recorded."""
    text = study_export.to_csv(store, list(engine.signs))
    store.audit(
        "study_exported", detail=f"{text.count(chr(10)) - 1} checks by {user['username']}", actor=user["username"]
    )
    return RawResponse(
        text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="case-data-deidentified-{auth.stamp()[:10]}.csv"',
            "Cache-Control": "no-store",
        },
    )


# ---- the IMNCI booklet -------------------------------------------------------------------------

# The Pakistan IMNCI chart booklet (2019), opened at a page from the "?" help.
BOOKLET = KNOWLEDGE / "guideline" / "pak_imnci_chartbook_2019.pdf"
pages = APIRouter()


@pages.get("/guideline/imnci-2019.pdf")
def booklet(request: Request):
    """Staff only: the booklet the rules come from."""
    if accounts.current(request.app.state.store, request.cookies.get(COOKIE)) is None:
        return RawResponse(
            b"",
            status_code=302,
            media_type="text/html; charset=utf-8",
            headers={"Location": "/login", "Cache-Control": "no-store"},
        )
    return RawResponse(BOOKLET.read_bytes(), media_type="application/pdf", headers={"Cache-Control": "no-store"})


def install(app: FastAPI) -> None:
    """Its routes on the staff pages' server, the IMNCI booklet, and Shalamar's codes API
    (bots/paediatrics/src/shalamar_paediatrics/integration_api.py)."""
    app.include_router(router)
    app.include_router(pages)
    integration_api.install(app)
