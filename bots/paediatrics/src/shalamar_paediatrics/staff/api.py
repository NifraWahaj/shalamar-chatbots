"""
The paediatric chatbot's own staff routes, at the addresses the staff pages have always used
(/api/v2): its children in the Patient Registry, its case tools (the IMNCI
chart and help, bringing a check-in forward, moving a check). The platform mounts them (`PaediatricBot.staff_api`) with its own
sign-in, permissions and refusals (src/shalamar/api_v2.py).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, status

from shalamar import programmes, registering, sources
from shalamar.api_models import Flowchart, Ok, PhoneIn, QuestionHelp
from shalamar.api_v2 import (
    DUPLICATE,
    NO_CASE,
    REFUSED,
    SIGNED_IN,
    Case,
    CaseMover,
    CaseReader,
    Problem,
    Registrar,
    _done,
    staff_router,
)
from shalamar.plug import Question, Rule
from shalamar_paediatrics.description import BOOKLET, DESCRIPTION, OUTCOME_OF, PROGRAMME
from shalamar_paediatrics.rules.engine import Engine as RulesEngine
from shalamar_paediatrics.staff import child_records, guideline, integration_api, movecase, registration
from shalamar_paediatrics.staff import models as pm
from shalamar_paediatrics.store import PaediatricStore

router = staff_router()


def _engine(request: Request) -> RulesEngine:
    """The chatbot's own rules (bots/paediatrics/src/shalamar_paediatrics/rules/engine.py)."""
    engine: RulesEngine = request.app.state.calls.bots[PROGRAMME].bot.conv.engine
    return engine


def _store(request: Request) -> PaediatricStore:
    """The chatbot's own store, over the platform's (bots/paediatrics/src/shalamar_paediatrics/store/)."""
    store: PaediatricStore = request.app.state.calls.bots[PROGRAMME].bot.conv.store
    return store


Engine = Annotated[RulesEngine, Depends(_engine)]
Store = Annotated[PaediatricStore, Depends(_store)]


def _paediatric(case: Case) -> str:
    """A paediatric case's own check (its tools: the path, check-ins, medicine, moving a check,
    clinician triage); another programme's case is not one (404)."""
    if case.programme != PROGRAMME:
        raise Problem(404, "Case not found.")
    return case.ref


PaediatricCase = Annotated[str, Depends(_paediatric)]


# ---- its children in the patient registry -------------------------------------------------------


def _childrens(user: Registrar) -> dict[str, Any]:
    """Staff who use the registry and work in this programme: another's never sees its children."""
    if PROGRAMME not in programmes.of_staff(user):
        raise Problem(403, registering.NOT_YOURS["error"])
    return user


ChildRegistrar = Annotated[dict[str, Any], Depends(_childrens)]


@router.post(
    "/registry/children/family", response_model=pm.Family, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def family(body: PhoneIn, user: ChildRegistrar, store: Store) -> Any:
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
def register(body: pm.RegisterIn, user: ChildRegistrar, store: Store) -> Any:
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
def add_child(body: pm.AddChildIn, user: ChildRegistrar, store: Store) -> Any:
    return _done(registration.add_child(store, user, body.family, body.child.model_dump(), body.confirm_duplicate))


@router.patch(
    "/registry/children/{child_id}",
    response_model=Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def edit_child(child_id: str, body: pm.EditChildIn, user: ChildRegistrar, store: Store) -> Any:
    """Correct a child's name, date of birth or MR number."""
    return _done(
        child_records.edit_child(store, user, body.family, child_id, body.child.model_dump(), body.confirm_duplicate)
    )


@router.post(
    "/registry/children/{child_id}/code",
    response_model=pm.CodesIssued,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def new_child_code(child_id: str, body: pm.ChildIdIn, user: ChildRegistrar, store: Store) -> Any:
    """A fresh 24-hour code for this child: lost, not used in time, or a new phone."""
    return _done(child_records.new_child_code(store, user, body.family, child_id))


@router.post(
    "/registry/children/{child_id}/mrs", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def add_child_mr(child_id: str, body: pm.ChildMrIn, user: ChildRegistrar, store: Store) -> Any:
    """Another MR number for this child."""
    return _done(child_records.add_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/mrs/remove",
    response_model=Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def remove_child_mr(child_id: str, body: pm.ChildMrIn, user: ChildRegistrar, store: Store) -> Any:
    return _done(child_records.remove_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/link", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def link_child(child_id: str, body: pm.ChildLinkIn, user: ChildRegistrar, store: Store) -> Any:
    """Mark this child as the same child as another record (a link only: nothing is merged)."""
    return _done(child_records.link_child(store, user, body.family, child_id, body.same_as))


@router.post(
    "/registry/children/{child_id}/unlink", response_model=Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def unlink_child(child_id: str, body: pm.ChildIdIn, user: ChildRegistrar, store: Store) -> Any:
    return _done(child_records.unlink_child(store, user, body.family, child_id))


# ---- its case tools --------------------------------------------------------------------------


@router.get("/flowchart", response_model=Flowchart, tags=["cases"], responses=SIGNED_IN)
def flowchart(user: CaseReader, engine: Engine) -> Any:
    return guideline.graph(engine)


@router.get("/guideline-help", response_model=dict[str, QuestionHelp], tags=["cases"], responses=SIGNED_IN)
def guideline_help(user: CaseReader, engine: Engine) -> Any:
    """For each question, where it comes from in the IMNCI booklet (the "?" beside it)."""
    return {
        sign: sources.about(
            DESCRIPTION,
            Question(
                text=h["question"],
                records=h["records"],
                who=h["who"],
                rules=tuple(
                    Rule(
                        r["name"],
                        outcome=OUTCOME_OF.get(r["colour"], ""),
                        source=BOOKLET.id,
                        page=r["page"],
                        where=r["source"],
                    )
                    for r in h["rules"]
                ),
            ),
        )
        for sign, h in guideline.guideline_help(engine).items()
    }


@router.post(
    "/cases/{case_id}/move",
    response_model=pm.MoveView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def move_case(user: CaseMover, case_id: PaediatricCase, body: pm.MoveIn, store: Store) -> Any:
    """Put a finished check on the right child, when the wrong one was picked.

    Only within the same family, and never onto the child it is already on. The move goes
    into the Audit Log and the case shows where it came from, so a clinical record is
    corrected in the open rather than quietly rewritten.
    """
    try:
        return movecase.move(store, user, case_id, body.child_id)
    except movecase.Refused as why:
        raise HTTPException(status_code=409, detail=str(why)) from why


def install(app: FastAPI) -> None:
    """Its routes on the staff pages' server, and Shalamar's codes API
    (bots/paediatrics/src/shalamar_paediatrics/staff/integration_api.py)."""
    app.include_router(router)
    integration_api.install(app)
