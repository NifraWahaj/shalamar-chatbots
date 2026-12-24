"""
The staff API, /api/v2: everything the staff pages (frontend/) read and do.

Each endpoint declares what it accepts and returns (src/shalamar/api_models.py) and the permission it
needs (src/shalamar/permissions.py; who has it is in config/access.yaml). The rules themselves live in accounts.py, numbers.py,
admin.py, assign.py, medicine.py, audit_log.py and health.py; this module only
puts them on the web.

Conventions:
    GET reads, POST creates or acts, PATCH changes part of something, DELETE ends it.
    A refusal is {"error": "..."}: 400 for a request the rules refuse, 401 signed out,
    403 not allowed, 404 no such thing, 409 a possible duplicate to confirm, 415 not JSON,
    422 a malformed request.
    Phone numbers travel in request bodies, never in a URL, so they cannot end up in an
    access log or a browser's history.
    A request with a body must say it is JSON: with the SameSite=Strict session cookie this
    keeps another site's form from acting on a signed-in staff member's behalf (PATCH and
    DELETE cannot come from a form at all).

Ordinary (not async) functions on purpose: FastAPI runs them in a worker thread, so the
password hashing at sign-in and the database never hold up other requests.
"""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Callable
from typing import Annotated, Any, Union

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.responses import Response as RawResponse
from pydantic import Field

from shalamar import (
    access_admin,
    accounts,
    announcements,
    assign,
    audit_log,
    auth,
    cases,
    chart,
    health,
    medicine,
    numbers,
    permissions,
    plug,
    programmes,
    registering,
    roles,
    sources,
    staff_actions,
    study,
)
from shalamar import api_models as m
from shalamar.store import PlatformStore

log = logging.getLogger("shalamar.api")

COOKIE = "sid"
PREFIX = "/api/v2"
WITH_BODY = {"POST", "PUT", "PATCH"}


class Problem(Exception):
    """A refusal, sent as {"error": ...} (plus any extra fields) with its status."""

    def __init__(self, status_code: int, error: str, **extra):
        self.status_code, self.body = status_code, {"error": error, **extra}


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _json_only(request: Request) -> None:
    if request.method in WITH_BODY and not request.headers.get("content-type", "").startswith("application/json"):
        raise Problem(415, "expected JSON")


def staff_router() -> APIRouter:
    """A router for the staff API: its address, its rules for every request (JSON only, never
    cached) and its refusals. A chatbot's own routes are made on one (its `staff_api`)."""
    return APIRouter(
        prefix=PREFIX,
        dependencies=[Depends(_json_only), Depends(_no_store)],
        responses={415: {"model": m.ApiError}, 422: {"model": m.ApiError}},
    )


router = staff_router()


# ---- the parts every endpoint shares ---------------------------------------------------------


def _store(request: Request):
    return request.app.state.store


def _signed_in(request: Request, store=Depends(_store)) -> dict:
    user = accounts.current(store, request.cookies.get(COOKIE))
    if user is None:
        raise Problem(401, "Please sign in again.")
    return user


def needs(*any_of: str) -> Callable[..., dict]:
    """The signed-in staff member, if they have one of these permissions (src/shalamar/permissions.py)."""
    if unknown := set(any_of) - set(permissions.PERMISSIONS):
        raise KeyError(f"no such permission: {sorted(unknown)}")  # a typo: fails when the module loads

    def check(user: dict = Depends(_signed_in)) -> dict:
        if not any(accounts.allowed(user, p) for p in any_of):
            raise Problem(403, "You do not have permission to do this.")
        return user

    check.__name__ = f"needs_{'_or_'.join(any_of)}"
    return check


Store = Annotated[PlatformStore, Depends(_store)]


def _calls(request: Request) -> plug.Calls:
    """The chatbots' hooks on the staff pages' server (src/shalamar/cases.py)."""
    return getattr(request.app.state, "calls", None) or plug.Calls([])


Calls = Annotated[plug.Calls, Depends(_calls)]
# The signed-in staff member, for each permission an endpoint needs (who has it: config/access.yaml).
SignedIn = Annotated[dict[str, Any], Depends(_signed_in)]
CaseReader = Annotated[dict[str, Any], Depends(needs("view_cases"))]
CaseActor = Annotated[dict[str, Any], Depends(needs("act_on_cases"))]
CaseMover = Annotated[dict[str, Any], Depends(needs("move_case"))]
Registrar = Annotated[dict[str, Any], Depends(needs("use_registry"))]
AlertReader = Annotated[dict[str, Any], Depends(needs("see_alerts", "see_admin_alerts", "use_registry"))]
CaseTaker = Annotated[dict[str, Any], Depends(needs("take_cases"))]
Withdrawer = Annotated[dict[str, Any], Depends(needs("withdraw_family"))]
CaseReviewer = Annotated[dict[str, Any], Depends(needs("review_cases"))]
Prescriber = Annotated[dict[str, Any], Depends(needs("prescribe_medicine"))]
StaffManager = Annotated[dict[str, Any], Depends(needs("manage_staff"))]
Pauser = Annotated[dict[str, Any], Depends(needs("pause_chatbot"))]
NumberCorrector = Annotated[dict[str, Any], Depends(needs("correct_number"))]
FamilyRemover = Annotated[dict[str, Any], Depends(needs("remove_family"))]
AuditReader = Annotated[dict[str, Any], Depends(needs("read_audit"))]
AuditExporter = Annotated[dict[str, Any], Depends(needs("export_audit"))]
StudyExporter = Annotated[dict[str, Any], Depends(needs("export_study"))]
AccessManager = Annotated[dict[str, Any], Depends(needs("manage_access"))]
Announcer = Annotated[dict[str, Any], Depends(needs("send_announcements"))]
SystemAdmin = Annotated[dict[str, Any], Depends(needs("see_system_details"))]

# The refusals an endpoint may send, for the OpenAPI contract.
Responses = dict[int | str, dict[str, Any]]
REFUSED: Responses = {400: {"model": m.ApiError}}
SIGNED_IN: Responses = {401: {"model": m.ApiError}, 403: {"model": m.ApiError}}
DUPLICATE: Responses = {409: {"model": m.DuplicateError}}


def _done(result: dict) -> dict:
    """A domain function's answer: itself, or a refusal (a possible duplicate is a 409)."""
    if "error" not in result:
        return result
    if result.get("refused"):
        raise Problem(403, result["error"])
    if result.get("needs_confirm"):
        raise Problem(409, result["error"], duplicate=result.get("duplicate", []), needs_confirm=True)
    raise Problem(400, result["error"])


def _cookie(token: str, max_age: int, secure: bool) -> str:
    flags = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
    return flags + ("; Secure" if secure else "")


def _me(user: dict) -> dict:
    mine = permissions.of(user)
    return {
        **user,
        "capabilities": {p: p in mine for p in permissions.PERMISSIONS},
    }


# ---- signing in and out ---------------------------------------------------------------------


@router.post("/auth/login", response_model=m.Me, tags=["auth"], responses={401: {"model": m.ApiError}})
def login(body: m.LoginIn, request: Request, response: Response, store: Store):
    token, user, error = accounts.login(store, body.username, body.password)
    if error or token is None or user is None:
        raise Problem(401, error or "Wrong username or password.")
    response.headers["Set-Cookie"] = _cookie(token, auth.SESSION_IDLE_HOURS * 3600, request.app.state.cookie_secure)
    return _me(user)


@router.post("/auth/logout", response_model=m.Ok, tags=["auth"])
def logout(request: Request, response: Response, store: Store):
    accounts.logout(store, request.cookies.get(COOKIE))
    response.headers["Set-Cookie"] = _cookie("", 0, request.app.state.cookie_secure)
    return {"ok": True}


@router.get("/auth/me", response_model=m.Me, tags=["auth"], responses=SIGNED_IN)
def me(user: SignedIn):
    return _me(user)


@router.get("/programmes", response_model=list[m.ProgrammeInfo], tags=["auth"], responses=SIGNED_IN)
def programme_list(user: SignedIn):
    """The programmes on the shared number, in their order, as each chatbot describes itself."""
    return [
        {
            "id": d.programme,
            "name": d.name,
            "case_prefix": d.case_prefix,
            "outcomes": [{**(sources.outcome(d, o.id) or {}), "told": o.told} for o in d.outcomes],
            "study": d.study is not None,
        }
        for d in programmes.described()
    ]


# ---- system status and the chatbot paused for everyone ----------------------------------------


@router.get("/system/status", response_model=m.SystemStatus, tags=["system"], responses=SIGNED_IN)
def system_status(user: SignedIn, store: Store, refresh: bool = False):
    """Whether it is paused, and the health checks (cached for a minute unless `refresh`).

    Everyone sees whether the chatbot is working; only administrators see each check, since
    the rest can do nothing about a token or a backup and a warning would only worry them.
    """
    checks, pause = health.status(force=refresh), staff_actions.pause_state(store)
    details = accounts.allowed(user, "see_system_details")
    states = {i["state"] for i in checks["items"]} | ({"fail"} if pause["paused"] else set())
    state = "fail" if "fail" in states else "warn" if "warn" in states and details else "ok"
    return {
        "state": state,
        "checked_at": checks["checked_at"],
        "health": checks if details else None,
        "pause": pause,
    }


@router.post("/system/delivery-handled", response_model=m.Health, tags=["system"], responses=SIGNED_IN)
def delivery_handled(user: SystemAdmin, store: Store):
    """Failed WhatsApp sends dealt with (the family phoned): System status shows only later ones."""
    store.audit("delivery_handled", detail=f"by {user['username']}")
    store.db.execute(
        "UPDATE alert SET seen_at=?, seen_by=? WHERE kind='send_failed' AND seen_at IS NULL",
        (auth.stamp(), user["name"]),
    )
    store.db.commit()
    health.clear_cache()
    return health.status(force=True)


def _may_pause(user: dict, programme: str) -> None:
    if stop := staff_actions.not_theirs_to_pause(user, programme):
        raise Problem(403, stop["error"])


@router.post("/system/pause", response_model=m.PauseState, tags=["system"], responses={**SIGNED_IN, **REFUSED})
def pause(body: m.PauseIn, user: Pauser, store: Store):
    _may_pause(user, body.programme)
    return _done(
        staff_actions.pause_everyone(store, body.reason, by=user["name"], note=body.note, programme=body.programme)
    )["paused"]


@router.delete("/system/pause", response_model=m.Resumed, tags=["system"], responses={**SIGNED_IN, **REFUSED})
def resume(user: Pauser, store: Store, calls: Calls, programme: Annotated[str, Query(max_length=50)] = ""):
    _may_pause(user, programme)
    return _done(
        staff_actions.resume_everyone(
            store,
            by=user["name"],
            case_of=lambda number, bot: cases.case_of(store, calls, number, bot),
            programme=programme,
        )
    )


# ---- alerts ---------------------------------------------------------------------------------


@router.get("/alerts", response_model=m.AlertList, tags=["alerts"], responses=SIGNED_IN)
def alerts(user: AlertReader, store: Store):
    """The clinical alerts of the programmes this staff member works in, and the system's, as their
    permissions allow."""
    return staff_actions.alert_list(
        store,
        clinical=accounts.allowed(user, "see_alerts"),
        admin=accounts.allowed(user, "see_admin_alerts"),
        registry=accounts.allowed(user, "use_registry"),
        staff_id=user["id"],
        programmes=programmes.of_staff(user),
    )


@router.post("/alerts/seen", response_model=m.Ok, tags=["alerts"], responses=SIGNED_IN)
def alerts_seen(body: m.AlertsSeenIn, user: AlertReader, store: Store):
    n = store.mark_alerts_seen(
        user["name"],
        body.id,
        clinical=accounts.allowed(user, "see_alerts"),
        admin=accounts.allowed(user, "see_admin_alerts"),
        registry=accounts.allowed(user, "use_registry"),
        staff_id=user["id"],
        programmes=programmes.of_staff(user),
    )
    store.audit("alert_seen", detail=f"{'all' if body.id is None else body.id} ({n}) by {user['username']}")
    return {"ok": True}


# ---- roles and permissions (administrators) --------------------------------------------------


@router.get("/access", response_model=m.AccessView, tags=["access"], responses=SIGNED_IN)
def access_view(user: AccessManager, store: Store):
    """Who can do what now: the saved set, or the agreed one (config/access.yaml)."""
    return access_admin.view(store)


@router.post("/access/preview", response_model=m.AccessPreview, tags=["access"], responses=SIGNED_IN)
def access_preview(body: m.AccessPolicyIn, user: AccessManager, store: Store):
    """What saving this would change, and anything that stops it. Saves nothing."""
    return access_admin.preview(store, user, body.policy.model_dump(mode="json"))


@router.put("/access", response_model=m.AccessView, tags=["access"], responses={**SIGNED_IN, **REFUSED})
def access_save(body: m.AccessPolicyIn, user: AccessManager, store: Store):
    """Saved as a new version, with the note, and recorded in the Audit Log."""
    return _done(access_admin.save(store, user, body.policy.model_dump(mode="json"), body.note))


@router.post("/access/reset", response_model=m.AccessView, tags=["access"], responses={**SIGNED_IN, **REFUSED})
def access_reset(body: m.AccessResetIn, user: AccessManager, store: Store):
    """Back to the agreed set (config/access.yaml), saved as a new version."""
    return _done(access_admin.reset(store, user, body.note))


@router.get("/access/history", response_model=list[m.AccessVersion], tags=["access"], responses=SIGNED_IN)
def access_history(user: AccessManager, store: Store):
    return access_admin.history(store)


# ---- staff accounts (administrators) --------------------------------------------------------


@router.get("/staff", response_model=list[m.StaffMember], tags=["staff"], responses=SIGNED_IN)
def staff_list(user: StaffManager, store: Store):
    return accounts.list_staff(store)


@router.get("/access/overview", response_model=m.RolesOverview, tags=["access"], responses=SIGNED_IN)
def access_overview(user: AccessManager, store: Store):
    """Each role, what it can do and who holds it."""
    return roles.overview(store.staff_list())


@router.get("/staff/options", response_model=m.StaffCatalogue, tags=["staff"], responses=SIGNED_IN)
def staff_options(user: StaffManager):
    """The roles, and the job titles with the roles each starts with."""
    return roles.catalogue()


@router.post(
    "/staff",
    response_model=m.StaffMember,
    status_code=status.HTTP_201_CREATED,
    tags=["staff"],
    responses={**SIGNED_IN, **REFUSED},
)
def staff_create(body: m.StaffIn, user: StaffManager, store: Store):
    return _done(
        accounts.create(
            store,
            user,
            body.username,
            body.name,
            body.roles,
            body.password,
            job_title=body.job_title,
            works_in=list(body.programmes),
        )
    )["staff"]


@router.patch(
    "/staff/{staff_id}",
    response_model=m.StaffMember,
    tags=["staff"],
    responses={**SIGNED_IN, **REFUSED, 404: {"model": m.ApiError}},
)
def staff_change(staff_id: str, body: m.StaffChange, user: StaffManager, store: Store):
    if store.staff_by_id(staff_id) is None:
        raise Problem(404, "Staff member not found.")
    return _done(
        accounts.change(
            store,
            user,
            staff_id,
            chosen=body.roles,
            active=body.active,
            password=body.password,
            job_title=body.job_title,
            works_in=list(body.programmes) if body.programmes is not None else None,
        )
    )["staff"]


def _of_theirs(store: PlatformStore, user: dict, phone: str) -> None:
    if stop := registering.of_theirs(store, user, phone):
        raise Problem(403, stop["error"])


# ---- the patient registry -------------------------------------------------------------------


@router.get("/registry/programmes", response_model=list[m.RegisterForm], tags=["registry"], responses=SIGNED_IN)
def registry_forms(user: Registrar):
    """What to fill in for each chatbot this staff member registers for (src/shalamar/registering.py)."""
    return registering.forms(user)


@router.post("/registry/find", response_model=m.FoundNumbers, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def find_numbers(body: m.FindIn, user: Registrar, store: Store, calls: Calls):
    """The numbers matching a search, or, with none, those that need something done and today's."""
    return _done(registering.find(store, calls, user, body.words))


@router.post(
    "/registry/numbers/open",
    response_model=m.RegisteredNumber,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def open_number(body: m.PhoneIn, user: Registrar, store: Store, calls: Calls):
    """One number, with its people in this staff member's chatbots; recorded in the Audit Log."""
    return _done(registering.number(store, calls, user, body.phone))


@router.post(
    "/registry/people",
    response_model=m.PersonCode,
    status_code=status.HTTP_201_CREATED,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def register_person(body: m.RegisterPersonIn, user: Registrar, store: Store, calls: Calls):
    """Someone for one chatbot, on a new number or one already registered, and their code."""
    return _done(
        registering.register(
            store,
            calls,
            user,
            body.programme,
            body.phone,
            dict(body.values),
            relation=body.relation,
            agreed=body.agreed,
            confirmed=body.confirm_duplicate,
            to_existing=body.to_existing,
        )
    )


@router.patch(
    "/registry/people/{person_id}",
    response_model=m.Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def edit_person(person_id: str, body: m.PersonIn, user: Registrar, store: Store, calls: Calls):
    """Correct a person's details."""
    return _done(
        registering.edit(
            store,
            calls,
            user,
            body.programme,
            body.phone,
            person_id,
            dict(body.values),
            confirmed=body.confirm_duplicate,
        )
    )


@router.post(
    "/registry/people/{person_id}/code",
    response_model=m.PersonCode,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def new_person_code(person_id: str, body: m.PersonCodeIn, user: Registrar, store: Store, calls: Calls):
    """A fresh 24-hour code for a person: lost, not used in time, or a new phone."""
    return _done(registering.new_code(store, calls, user, body.programme, body.phone, person_id))


@router.post("/registry/numbers/stop", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def stop_programme(body: m.PersonCodeIn, user: Registrar, store: Store):
    """The number no longer uses this chatbot; its codes not yet used stop working at once."""
    return _done(registering.stop(store, user, body.programme, body.phone))


@router.post(
    "/registry/families/remove", response_model=m.FamilyRemoved, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def remove_family(body: m.PhoneIn, user: FamilyRemover, store: Store, calls: Calls):
    """The family and all their records, after a backup of the database; each chatbot that keeps
    records of its own is told to remove theirs (its `forget` hook). Only by someone who works in
    every chatbot the family uses, since all of their records go."""
    if store.programmes(body.phone) - programmes.of_staff(user):
        raise Problem(403, "This family uses a chatbot you do not work in.")
    return _done(numbers.remove_family(store, user, body.phone, calls.forget))


@router.post("/registry/numbers/access", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def set_access(body: m.AccessIn, user: Registrar, store: Store):
    _of_theirs(store, user, body.phone)
    return _done(numbers.set_access(store, user, body.phone, body.on))


@router.post(
    "/registry/numbers/change",
    response_model=m.NumberChanged,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def change_number(body: m.NewNumberIn, user: NumberCorrector, store: Store):
    """Correct a wrong digit in a family's number, keeping their children and their history.

    Has a permission of its own (correct_number): it moves every record the number holds,
    and getting it wrong a second time hands the family's codes to another stranger.
    """
    _of_theirs(store, user, body.phone)
    return _done(numbers.change_number(store, user, body.phone, body.new_phone))


@router.post("/registry/numbers/language", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def set_language(body: m.LanguageIn, user: Registrar, store: Store):
    """The language the chatbot writes to this family in. A family who cannot read the language
    they are stuck in cannot be told the words that change it, so staff have the switch too."""
    _of_theirs(store, user, body.phone)
    return _done(numbers.set_language(store, user, body.phone, body.language))


# One child: their own sign-in code, further MR numbers, the same child as another (child_codes.py).


# ---- hospital announcements (src/shalamar/announcements.py) ---------------------------------


def _subjects(calls: plug.Calls, who: announcements.Sender) -> list[dict]:
    """Who a notice can be about: the subjects (`notice_subjects`) of each chatbot `who` works in. A
    chatbot that fails or is slow names none this time."""
    out: list[dict] = []
    for programme in programmes.known():
        if programme in who.works_in and calls.has(programme, "notice_subjects"):
            with contextlib.suppress(plug.Calls.Failed):
                out += list(calls(programme, "notice_subjects") or [])
    return out


@router.get("/announcements", response_model=list[m.AnnouncementRow], tags=["announcements"], responses=SIGNED_IN)
def announcement_history(user: Announcer, store: Store):
    """The notices sent, newest first, with how many families each reached: those to all families and
    to the chatbots this staff member works in."""
    return announcements.history(store, announcements.sender(user))


@router.get("/announcements/recipients", response_model=m.Recipients, tags=["announcements"], responses=SIGNED_IN)
def announcement_recipients(user: Announcer):
    """Whom this staff member can send a notice to."""
    return announcements.choices(announcements.sender(user))


@router.post(
    "/announcements/preview",
    response_model=m.AnnouncementReach,
    tags=["announcements"],
    responses={**SIGNED_IN, **REFUSED},
)
def announcement_preview(body: m.AudienceIn, user: Announcer, store: Store, calls: Calls):
    """How many families a notice would reach now, and why any would not."""
    who = announcements.sender(user)
    return _done(
        announcements.preview(
            store, who, body.audience, body.family, body.child_id, _subjects(calls, who), body.programme
        )
    )


@router.post(
    "/announcements",
    response_model=m.AnnouncementSent,
    status_code=status.HTTP_201_CREATED,
    tags=["announcements"],
    responses={**SIGNED_IN, **REFUSED},
)
def send_announcement(body: m.AnnouncementIn, user: Announcer, store: Store, calls: Calls):
    """Send a notice now."""
    who = announcements.sender(user)
    return _done(
        announcements.send(
            store,
            who,
            user,
            body.kind,
            body.text,
            body.audience,
            body.family,
            body.child_id,
            _subjects(calls, who),
            body.programme,
        )
    )


# ---- triage cases ---------------------------------------------------------------------------


def _case(case_id: str, user: dict = Depends(_signed_in), store=Depends(_store), calls=Depends(_calls)) -> cases.Case:
    """A case of a programme this staff member works in, named by its case number (P-0001) or its
    chatbot's own id for it; or 404. Asked only of a signed-in staff member, after their role
    (each endpoint names `user` first), so a refusal never says whether it exists."""
    found = cases.resolve(store, calls, case_id)
    if found is None or found.programme not in programmes.of_staff(user):
        raise Problem(404, "Case not found.")
    return found


Case = Annotated[cases.Case, Depends(_case)]
NO_CASE: Responses = {404: {"model": m.ApiError}}


def _described(programme: str) -> plug.Description:
    return next(d for d in programmes.described() if d.programme == programme)


def _filed(store, calls: plug.Calls, case: cases.Case) -> tuple[str, str]:
    """Whom a case's entries in the Audit Log are filed under: who the case is about, as its chatbot
    names them (a child, who leads to the family), else the family."""
    subject = cases.subject(calls, case)
    if subject:
        return "", subject
    reach = _reach(store, calls, case)
    return (reach.household if reach else ""), ""


def _reach(store, calls: plug.Calls, case: cases.Case) -> cases.Reach | None:
    try:
        return cases.reach(store, calls, case)
    except plug.Calls.Failed as exc:
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc


@router.get("/cases", response_model=list[m.CaseSummary], tags=["cases"], responses=SIGNED_IN)
def case_list(user: CaseReader, store: Store, calls: Calls):
    """Every conversation of the programmes this staff member works in, newest first: initials
    and a case number only (src/shalamar/cases.py)."""
    return cases.case_rows(store, calls, user)


def case(user: CaseReader, case: Case, store: Store, calls: Calls):
    """One case: its chatbot's own page (the paediatric chatbot's: its path, conversation,
    check-ins and the child's profile), or its account of it in the shared shape
    (src/shalamar/cases.py). Reading it is recorded here, by the server, so a record fetched without
    the portal (straight from the API) is in the Audit Log too; once per person per case every half
    hour, so a page refreshing it every few seconds does not fill the log (store.audit_viewed).
    Put on the server with the chatbots' own page shapes (`_case_route`)."""
    try:
        page = cases.case_page(store, calls, case)
    except plug.Calls.Failed as exc:
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc
    if page is None:
        raise Problem(404, "Case not found.")
    _record_view(store, calls, user, case)
    return page


def _case_route(calls: plug.Calls) -> APIRouter:
    """GET /cases/{case_id}, its answer in the shape of any of the chatbots' own case pages
    (`case_model`) or the shared one."""
    own = [shape for p in programmes.known() if (shape := calls.attribute(p, "case_model")) is not None]
    shapes: Any = own[0] if len(own) == 1 else Union[tuple(own)] if own else None  # noqa: UP007
    out = staff_router()
    out.add_api_route(
        "/cases/{case_id}",
        case,
        methods=["GET"],
        response_model=(shapes | m.SharedCase) if shapes is not None else m.SharedCase,
        tags=["cases"],
        responses={**SIGNED_IN, **NO_CASE},
    )
    return out


def _record_view(store, calls: plug.Calls, user, case: cases.Case) -> None:
    """Opening a case, in the Audit Log by its case number and programme (IDs only), with where its
    family is and who it is about when its chatbot says (`case_reach`, `case_subject`)."""
    where = None
    if calls.has(case.programme, "case_reach"):
        try:
            where = cases.reach(store, calls, case)
        except plug.Calls.Failed:
            where = None
    store.audit_viewed(
        user["username"],
        f"{case.number} {case.programme}",
        channel=(where.channel or "") if where else "",
        sender_id=(where.sender or "") if where else "",
        subject=cases.subject(calls, case),
    )


@router.post("/cases/{case_id}/views", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE})
def case_viewed(user: CaseReader, case: Case, store: Store, calls: Calls):
    """A staff member opened the case: access to a patient's record, recorded with who it was.
    (Reading the case records it too; this stays for pages that open a case without reading it.)"""
    _record_view(store, calls, user, case)
    return {"ok": True}


# ---- a chatbot's chart -------------------------------------------------------------------------


@router.get("/programmes/{programme}/chart", response_model=m.Flowchart, tags=["cases"], responses=SIGNED_IN)
def programme_chart(programme: str, user: CaseReader):
    """Everything this chatbot can ask and conclude (Description.path), for its cases' Path tab."""
    described = next((d for d in programmes.described() if d.programme == programme), None)
    drawn = chart.of(described) if described and programme in programmes.of_staff(user) else None
    if drawn is None:
        raise Problem(404, "Page not found.")
    return drawn


# ---- a chatbot's own parts of the staff pages -------------------------------------------------


@router.get("/parts", response_model=list[m.BotPart], tags=["parts"], responses=SIGNED_IN)
def bot_parts(user: SignedIn, calls: Calls):
    """Every part the chatbots declare (Description.parts) that this account may see: of the programmes
    they work in, and allowed by their role."""
    return [
        {
            "programme": d.programme,
            "programme_name": d.name,
            "id": p.id,
            "title": p.title,
            "where": p.where,
            "can_act": bool(p.acts) and accounts.allowed(user, p.acts),
        }
        for d in programmes.described()
        if d.programme in programmes.of_staff(user) and d.programme in calls.bots
        for p in d.parts
        if accounts.allowed(user, p.needs)
    ]


def _part(
    user: dict, calls: plug.Calls, programme: str, part_id: str, where: str, *, acting: bool = False
) -> plug.Part:
    """The part this address names, if this account may see it (or do something on it); else 404, or 403
    when their role is what stops them."""
    one = calls.bots.get(programme)
    part = next((p for p in (one.description.parts if one else ()) if p.id == part_id and p.where == where), None)
    if part is None or programme not in programmes.of_staff(user) or (acting and not part.acts):
        raise Problem(404, "Page not found.")
    if not accounts.allowed(user, part.needs) or (acting and not accounts.allowed(user, part.acts)):
        raise Problem(403, "You do not have permission to do this.")
    return part


def _ask(calls: plug.Calls, programme: str, hook: str, *args: Any) -> Any:
    """What the chatbot's hook gives; its own refusal in its words, a failure as a 503."""
    try:
        return calls(programme, hook, *args)
    except plug.Refused as why:
        raise Problem(400, str(why) or "The action could not be completed.") from why
    except plug.Calls.Failed as exc:
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc


def _from_bot(calls: plug.Calls, programme: str, hook: str, *args: Any) -> dict:
    """What the chatbot answers for its part; its own refusal in its words, any failure as a 503."""
    out = _ask(calls, programme, hook, *args)
    try:
        json.dumps(out)
        if not isinstance(out, dict):
            raise TypeError(f"{hook} gave a {type(out).__name__}, not a dict")
    except (TypeError, ValueError) as exc:
        log.exception("a chatbot's part of the staff pages failed", extra={"bot": programme, "hook": hook})
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc
    return out


def _who(user: dict) -> dict:
    """What a chatbot is told about the staff member acting on its part."""
    return {"username": user["username"], "name": user["name"]}


PartData = dict[str, Any]


@router.get(
    "/cases/{case_id}/parts/{part_id}", response_model=PartData, tags=["parts"], responses={**SIGNED_IN, **NO_CASE}
)
def case_part(user: CaseReader, case: Case, part_id: str, store: Store, calls: Calls):
    """A tab of a chatbot's own on one of its cases: the chatbot is given only that case's own id.
    Reading it is recorded as opening the case."""
    part = _part(user, calls, case.programme, part_id, "case")
    out = _from_bot(calls, case.programme, "staff_part", part.id, case.ref)
    _record_view(store, calls, user, case)
    return out


@router.post(
    "/cases/{case_id}/parts/{part_id}",
    response_model=PartData,
    tags=["parts"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def case_part_act(user: CaseReader, case: Case, part_id: str, body: PartData, store: Store, calls: Calls):
    """Something a staff member does on a chatbot's own tab, recorded in the Audit Log once done."""
    part = _part(user, calls, case.programme, part_id, "case", acting=True)
    out = _from_bot(calls, case.programme, "staff_act", part.id, case.ref, body, _who(user))
    family, subject = _filed(store, calls, case)
    store.audit(
        "part_used", family=family, subject=subject, detail=f"{case.number} {case.programme} {part.title}",
        actor=user["username"],
    )  # fmt: skip
    return out


@router.get(
    "/programmes/{programme}/parts/{part_id}",
    response_model=PartData,
    tags=["parts"],
    responses={**SIGNED_IN, **NO_CASE},
)
def menu_part(user: SignedIn, programme: str, part_id: str, store: Store, calls: Calls):
    """A page of a chatbot's own from the menu; opening it is recorded."""
    part = _part(user, calls, programme, part_id, "menu")
    out = _from_bot(calls, programme, "staff_part", part.id, None)
    store.audit_viewed(user["username"], f"{_described(programme).name}: {part.title}", action="part_viewed")
    return out


@router.post(
    "/programmes/{programme}/parts/{part_id}",
    response_model=PartData,
    tags=["parts"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def menu_part_act(user: SignedIn, programme: str, part_id: str, body: PartData, store: Store, calls: Calls):
    """Something a staff member does on a chatbot's own page, recorded in the Audit Log once done."""
    part = _part(user, calls, programme, part_id, "menu", acting=True)
    out = _from_bot(calls, programme, "staff_act", part.id, None, body, _who(user))
    store.audit("part_used", detail=f"{_described(programme).name}: {part.title}", actor=user["username"])
    return out


@router.post(
    "/cases/{case_id}/checkin-now", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def checkin_now(user: CaseActor, case: Case, store: Store, calls: Calls):
    """Bring a waiting check-in forward to now: staff checking on a family early. The chatbot sends it
    in its next scheduled round."""
    if not calls.has(case.programme, "checkin_now"):
        raise Problem(404, "Page not found.")
    reach = _reach(store, calls, case)
    if reach and store.held(reach.household, case.programme):
        raise Problem(400, "The chatbot is stopped for this family.")
    _ask(calls, case.programme, "checkin_now", case.ref)
    family, subject = _filed(store, calls, case)
    store.audit(
        "checkin_brought_forward", family=family, subject=subject, detail=f"{case.number} {case.programme}",
        actor=user["username"],
    )  # fmt: skip
    return {"ok": True}


@router.get(
    "/cases/{case_id}/medicine", response_model=m.MedicineView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE}
)
def medicine_view(user: CaseReader, case: Case, store: Store):
    """The medicines added to this case and what the family answered (src/shalamar/medicine.py)."""
    _has_reminders(case)
    return medicine.view(store, user, case)


@router.post(
    "/cases/{case_id}/medicine",
    response_model=m.MedicineView,
    status_code=status.HTTP_201_CREATED,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def medicine_start(user: Prescriber, case: Case, body: m.MedicineIn, store: Store, calls: Calls):
    """Reminders for a prescribed medicine (Medical Officer or PG Trainee and above). The family
    is told the medicine and its precautions at once."""
    _has_reminders(case)
    try:
        return _done(medicine.start(store, calls, user, case, body.course.model_dump()))
    except plug.Calls.Failed as exc:
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc


@router.post(
    "/cases/{case_id}/medicine/{course_id}/stop",
    response_model=m.MedicineView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def medicine_stop(user: Prescriber, case: Case, course_id: str, store: Store, calls: Calls):
    """The family is told the doctor has stopped the reminders."""
    _has_reminders(case)
    return _done(medicine.stop(store, calls, user, case, course_id))


def _has_reminders(case: cases.Case) -> None:
    if _described(case.programme).reminders is None:
        raise Problem(404, "Page not found.")


@router.get("/cases/{case_id}/study", response_model=m.StudyView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE})
def study_view(user: CaseReader, case: Case, store: Store, calls: Calls):
    """The family's opening words, the chatbot's result and the doctor's own triage and findings, for
    a chatbot with a study (src/shalamar/study.py)."""
    described = _with_study(case.programme)
    return _answering(lambda: study.view(store, calls, described, user, case))


@router.post(
    "/cases/{case_id}/study",
    response_model=m.StudyView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def study_save(user: CaseReader, case: Case, body: m.DoctorFindingsIn, store: Store, calls: Calls):
    """The doctor's own triage and what they found (the record_findings permission)."""
    described = _with_study(case.programme)
    return _done(_answering(lambda: study.save(store, calls, described, user, case, **body.model_dump())))


@router.get(
    "/programmes/{programme}/study.csv",
    tags=["audit"],
    response_class=RawResponse,
    responses={
        **SIGNED_IN,
        **NO_CASE,
        **REFUSED,
        200: {"content": {"text/csv": {}}, "description": "One row per case, de-identified."},
    },
)
def study_export(programme: str, user: StudyExporter, store: Store, calls: Calls):
    """One chatbot's case data, de-identified: study codes instead of names, no numbers, dates or
    families' own words, without the families who left the study. Recorded in the Audit Log."""
    if programme not in programmes.of_staff(user):
        raise Problem(404, "Page not found.")
    described = _with_study(programme)
    out = _done(_answering(lambda: study.export(store, calls, described)))
    store.audit(
        "study_exported",
        detail=f"{described.name}: {out['cases']} case{'' if out['cases'] == 1 else 's'} by {user['username']}",
        actor=user["username"],
    )
    return RawResponse(
        out["csv"],
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="case-data-deidentified-{programme}-{auth.stamp()[:10]}.csv"',
            "Cache-Control": "no-store",
        },
    )


def _with_study(programme: str) -> plug.Description:
    if (described := _described(programme)).study is None:
        raise Problem(404, "Page not found.")
    return described


def _answering(ask: Callable[[], dict]) -> dict:
    try:
        return ask()
    except plug.Calls.Failed as exc:
        raise Problem(503, "This chatbot is temporarily unavailable. Please try again.") from exc


@router.get("/staff-messages", response_model=list[m.StaffMessage], tags=["cases"], responses=SIGNED_IN)
def staff_messages(user: CaseReader, programme: str):
    """The agreed messages staff may send a family of this programme when they stop the chatbot
    (each chatbot's own, from its description)."""
    if programme not in programmes.of_staff(user):
        return []
    return [dict(m) for m in _described(programme).staff_messages]


@router.get(
    "/cases/{case_id}/chatbots",
    response_model=list[m.FamilyChatbot],
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE},
)
def case_chatbots(user: CaseActor, case: Case, store: Store, calls: Calls):
    """The chatbots staff may stop for this family from this case: its own first."""
    return staff_actions.chatbots_of(store, case, _reach(store, calls, case), programmes.of_staff(user))


def _others(store: Any, case: cases.Case, reach: Any, user: dict, every: bool) -> list[str]:
    theirs = staff_actions.chatbots_of(store, case, reach, programmes.of_staff(user)) if every else []
    return [c["programme"] for c in theirs if c["programme"] != case.programme]


@router.post(
    "/cases/{case_id}/stop", response_model=m.Sent, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_stop(user: CaseActor, case: Case, body: m.StopIn, store: Store, calls: Calls):
    """Stop this case's chatbot for the family, or every one of theirs: their later messages are kept, not answered,
    an emergency included. Optionally send one of the agreed messages."""
    reach = _reach(store, calls, case)
    return _done(
        staff_actions.stop(
            store,
            case,
            reach,
            _described(case.programme),
            body.message,
            by=user["name"],
            others=_others(store, case, reach, user, body.every),
        )
    )


@router.post(
    "/cases/{case_id}/withdraw", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_withdraw(user: Withdrawer, case: Case, store: Store, calls: Calls):
    """The family asked Shalamar to stop taking part in this programme's study: no more messages
    for it, and left out of its study export from now on. Their earlier conversations are kept."""
    reach = _reach(store, calls, case)

    def withdrawn(numbers: list[str]) -> None:
        if calls.has(case.programme, "withdrawn"):
            calls(case.programme, "withdrawn", numbers)

    return _done(staff_actions.withdraw(store, case, reach, by=user["name"], withdrawn=withdrawn))


@router.post(
    "/cases/{case_id}/messages", response_model=m.Sent, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_send(user: CaseActor, case: Case, body: m.SendIn, store: Store, calls: Calls):
    reach = _reach(store, calls, case)
    return _done(staff_actions.send(store, case, reach, _described(case.programme), body.message, by=user["name"]))


@router.post(
    "/cases/{case_id}/resume", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_resume(user: CaseActor, case: Case, body: m.ResumeIn, store: Store, calls: Calls):
    reach = _reach(store, calls, case)
    return _done(
        staff_actions.resume(
            store,
            case,
            reach,
            _described(case.programme),
            by=user["name"],
            case_of=lambda number, programme: cases.case_of(store, calls, number, programme),
            others=_others(store, case, reach, user, body.every),
        )
    )


@router.post(
    "/cases/{case_id}/doctor-chat",
    response_model=m.DoctorSent,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def doctor_message(user: CaseActor, case: Case, body: m.DoctorMessageIn, store: Store, calls: Calls):
    """A message to the family under the doctor's name. The chatbot keeps running; for 15
    minutes, replies that are not answers to its questions go to the doctor."""
    return _done(staff_actions.doctor_message(store, case, _reach(store, calls, case), body.text, by=user["name"]))


@router.delete(
    "/cases/{case_id}/doctor-chat", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def doctor_end(user: CaseActor, case: Case, store: Store, calls: Calls):
    """The family's replies go back to the chatbot, which says so mid-check (its `doctor_ended`)."""
    reach = _reach(store, calls, case)
    note = None
    if reach and reach.sender and calls.has(case.programme, "doctor_ended"):
        try:
            note = calls(case.programme, "doctor_ended", reach.sender, user["name"])
        except plug.Calls.Failed:
            note = None
    return _done(staff_actions.doctor_end(store, case, reach, by=user["name"], note=note))


@router.get(
    "/cases/{case_id}/assignment", response_model=m.AssignmentView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE}
)
def assignment(user: CaseReader, case: Case, store: Store):
    return assign.view(store, user, case)


@router.post(
    "/cases/{case_id}/assignment/take",
    response_model=m.AssignmentView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def take(user: CaseTaker, case: Case, store: Store, calls: Calls):
    family, subject = _filed(store, calls, case)
    return _done(assign.take(store, user, case, family=family, subject=subject))


@router.post(
    "/cases/{case_id}/assignment/review",
    response_model=m.AssignmentView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def review(user: CaseReviewer, case: Case, body: m.ReviewIn, store: Store, calls: Calls):
    family, subject = _filed(store, calls, case)
    reach = _reach(store, calls, case)
    home = reach.household if reach else ""
    return _done(assign.review(store, user, case, body.note, family=family, subject=subject, home=home))


# ---- the audit log --------------------------------------------------------------------------


class AuditQuery(m.Input):
    start: str | None = Field(default=None, max_length=25, description="From this moment (ISO), inclusive.")
    end: str | None = Field(default=None, max_length=25, description="Before this moment (ISO).")
    tab: m.AuditTab = ""
    category: str = Field(default="", max_length=20)
    who: str = Field(default="", max_length=200)
    q: str = Field(default="", max_length=200)
    limit: int = Field(default=5000, ge=1, le=10000)


def _audit(store, calls: plug.Calls, user: dict, f: AuditQuery) -> list[dict]:
    """The entries, with patient details only for staff who may see them, in the programmes they work in."""
    named = programmes.of_staff(user) if permissions.has(user, "read_audit_patients") else set()
    return audit_log.rows(store, calls, f.start, f.end, f.limit, patients_of=named)


@router.get("/audit", response_model=m.AuditPage, tags=["audit"], responses=SIGNED_IN)
def audit(user: AuditReader, store: Store, calls: Calls, f: Annotated[AuditQuery, Query()]):
    """Newest first. The date range is asked of the database; the other filters of what it gives."""
    period = _audit(store, calls, user, f)
    others = {"category": f.category, "who": f.who, "q": f.q}
    return {
        "entries": audit_log.matching(period, tab=f.tab, **others),
        "counts": {t or "all": len(audit_log.matching(period, tab=t, **others)) for t in ("staff", "other", "")},
        "people": sorted({e["who"] for e in period if e["by"] == "staff"}),
        "categories": audit_log.CATEGORIES,
    }


@router.get("/audit/verify", response_model=m.AuditSeal, tags=["audit"], responses=SIGNED_IN)
def audit_verify(user: AuditReader, store: Store):
    return store.verify_audit()


@router.get(
    "/audit/export.csv",
    tags=["audit"],
    response_class=RawResponse,
    responses={**SIGNED_IN, 200: {"content": {"text/csv": {}}, "description": "The entries as CSV."}},
)
def audit_export(user: AuditExporter, store: Store, calls: Calls, f: Annotated[AuditQuery, Query()]):
    """What the page shows this person, as a spreadsheet; recorded."""
    entries = audit_log.matching(_audit(store, calls, user, f), tab=f.tab, category=f.category, who=f.who, q=f.q)
    store.audit("audit_exported", detail=f"{len(entries)} entries by {user['username']}", actor=user["username"])
    return RawResponse(
        audit_log.to_csv(entries),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="audit-log-{auth.stamp()[:10]}.csv"',
            "Cache-Control": "no-store",
        },
    )


# ---- putting it on the server ---------------------------------------------------------------


# Starlette's handlers take any Exception; each is registered for one kind only.
def _problem(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, Problem):
        raise exc
    return JSONResponse(exc.body, status_code=exc.status_code, headers={"Cache-Control": "no-store"})


def _malformed(request: Request, exc: Exception) -> JSONResponse:
    """FastAPI's list of problems, as one sentence like every other refusal."""
    if not isinstance(exc, RequestValidationError):
        raise exc
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", ())[1:]) or "request"
    return JSONResponse(
        {"error": f"{where}: {first.get('msg', 'invalid')}"}, status_code=422, headers={"Cache-Control": "no-store"}
    )


def install(app: FastAPI, store, calls: plug.Calls, cookie_secure: bool) -> None:
    """Add the API to the server, with each chatbot's own routes (its `staff_api`); before any
    catch-all route, which would otherwise answer first."""
    app.state.store, app.state.calls, app.state.cookie_secure = store, calls, cookie_secure
    app.include_router(router)
    app.include_router(_case_route(calls))
    for programme in programmes.known():
        if calls.has(programme, "staff_api"):
            try:
                calls.bots[programme].bot.staff_api(app)
            except Exception:  # its own pages do without; the rest of the portal starts
                log.exception("a chatbot's own staff routes could not be added", extra={"bot": programme})
    app.add_exception_handler(Problem, _problem)
    app.add_exception_handler(RequestValidationError, _malformed)
