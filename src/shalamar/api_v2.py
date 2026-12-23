"""
The staff API, /api/v2: everything the staff pages (frontend/) read and do.

Each endpoint declares what it accepts and returns (src/shalamar/api_models.py) and the permission it
needs (src/shalamar/permissions.py; who has it is in config/access.yaml). The rules themselves live in accounts.py, registration.py,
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

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.responses import Response as RawResponse
from pydantic import Field

from shalamar import (
    access_admin,
    accounts,
    admin,
    announcements,
    assign,
    audit_log,
    auth,
    cases,
    health,
    medicine,
    movecase,
    permissions,
    plug,
    programmes,
    registration,
    roles,
    staff_actions,
    study,
    study_export,
)
from shalamar import api_models as m
from shalamar.engine import Engine as RulesEngine
from shalamar.store import SQLiteStore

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


router = APIRouter(
    prefix=PREFIX,
    dependencies=[Depends(_json_only), Depends(_no_store)],
    responses={415: {"model": m.ApiError}, 422: {"model": m.ApiError}},
)


# ---- the parts every endpoint shares ---------------------------------------------------------


def _conv(request: Request):
    return request.app.state.conv


def _store(request: Request):
    return request.app.state.conv.store


def _engine(request: Request):
    return request.app.state.conv.engine


def _signed_in(request: Request, store=Depends(_store)) -> dict:
    user = accounts.current(store, request.cookies.get(COOKIE))
    if user is None:
        raise Problem(401, "Please sign in again.")
    return user


def needs(permission: str) -> Callable[..., dict]:
    """The signed-in staff member, if they have `permission` (src/shalamar/permissions.py)."""
    if permission not in permissions.PERMISSIONS:
        raise KeyError(f"no such permission: {permission}")  # a typo: fails when the module loads

    def check(user: dict = Depends(_signed_in)) -> dict:
        if not accounts.allowed(user, permission):
            raise Problem(403, "Your account does not allow this.")
        return user

    check.__name__ = f"needs_{permission}"
    return check


Store = Annotated[SQLiteStore, Depends(_store)]
Engine = Annotated[RulesEngine, Depends(_engine)]
# The signed-in staff member, for each permission an endpoint needs (who has it: config/access.yaml).
SignedIn = Annotated[dict, Depends(_signed_in)]
CaseReader = Annotated[dict, Depends(needs("view_cases"))]
CaseActor = Annotated[dict, Depends(needs("act_on_cases"))]
CaseMover = Annotated[dict, Depends(needs("move_case"))]
Registrar = Annotated[dict, Depends(needs("use_registry"))]
AlertReader = Annotated[dict, Depends(needs("see_alerts"))]
CaseTaker = Annotated[dict, Depends(needs("take_cases"))]
CaseReviewer = Annotated[dict, Depends(needs("review_cases"))]
Prescriber = Annotated[dict, Depends(needs("prescribe_medicine"))]
StaffManager = Annotated[dict, Depends(needs("manage_staff"))]
Pauser = Annotated[dict, Depends(needs("pause_chatbot"))]
FamilyRemover = Annotated[dict, Depends(needs("remove_family"))]
AuditReader = Annotated[dict, Depends(needs("read_audit"))]
AuditExporter = Annotated[dict, Depends(needs("export_audit"))]
AccessManager = Annotated[dict, Depends(needs("manage_access"))]
Announcer = Annotated[dict, Depends(needs("send_announcements"))]
SystemAdmin = Annotated[dict, Depends(needs("see_system_details"))]

# The refusals an endpoint may send, for the OpenAPI contract.
Responses = dict[int | str, dict[str, Any]]
REFUSED: Responses = {400: {"model": m.ApiError}}
SIGNED_IN: Responses = {401: {"model": m.ApiError}, 403: {"model": m.ApiError}}
DUPLICATE: Responses = {409: {"model": m.DuplicateError}}


def _done(result: dict) -> dict:
    """A domain function's answer: itself, or a refusal (a possible duplicate is a 409)."""
    if "error" not in result:
        return result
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
    return [{"id": d.programme, "name": d.name, "case_prefix": d.case_prefix} for d in programmes.described()]


# ---- system status and the chatbot paused for everyone ----------------------------------------


@router.get("/system/status", response_model=m.SystemStatus, tags=["system"], responses=SIGNED_IN)
def system_status(user: SignedIn, store: Store, engine: Engine, refresh: bool = False):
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


@router.post("/system/pause", response_model=m.PauseState, tags=["system"], responses={**SIGNED_IN, **REFUSED})
def pause(body: m.PauseIn, user: Pauser, store: Store, engine: Engine):
    return _done(staff_actions.pause_everyone(store, body.reason, by=user["name"], note=body.note))["paused"]


@router.delete("/system/pause", response_model=m.Resumed, tags=["system"], responses={**SIGNED_IN, **REFUSED})
def resume(user: Pauser, store: Store, engine: Engine):
    return _done(staff_actions.resume_everyone(store, by=user["name"]))


# ---- alerts ---------------------------------------------------------------------------------


@router.get("/alerts", response_model=m.AlertList, tags=["alerts"], responses=SIGNED_IN)
def alerts(user: AlertReader, store: Store):
    """The alerts of the programmes this staff member works in."""
    return staff_actions.alert_list(
        store,
        admin=accounts.allowed(user, "see_admin_alerts"),
        staff_id=user["id"],
        programmes=programmes.of_staff(user),
    )


@router.post("/alerts/seen", response_model=m.Ok, tags=["alerts"], responses=SIGNED_IN)
def alerts_seen(body: m.AlertsSeenIn, user: AlertReader, store: Store):
    n = store.mark_alerts_seen(
        user["name"],
        body.id,
        admin=accounts.allowed(user, "see_admin_alerts"),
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
        raise Problem(404, "No such staff member.")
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


# ---- the patient registry -------------------------------------------------------------------


@router.get("/registry/families", response_model=list[m.Family], tags=["registry"], responses=SIGNED_IN)
def families(user: Registrar, store: Store):
    return registration.families(store)


@router.post(
    "/registry/families",
    response_model=m.CodesIssued,
    status_code=status.HTTP_201_CREATED,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def register(body: m.RegisterIn, user: Registrar, store: Store):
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


@router.post("/registry/numbers/programmes", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def set_number_programmes(body: m.ProgrammesIn, user: Registrar, store: Store):
    """The programmes a registered number may use: what the shared menu lets it pick."""
    return _done(programmes.set_programmes(store, user, body.phone, list(body.programmes)))


@router.post(
    "/registry/families/remove", response_model=m.FamilyRemoved, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def remove_family(body: m.PhoneIn, user: FamilyRemover, store: Store):
    """The family and all their records, after a backup of the database."""
    return _done(registration.remove_family(store, user, body.phone))


@router.post("/registry/numbers/access", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def set_access(body: m.AccessIn, user: Registrar, store: Store):
    return _done(registration.set_access(store, user, body.phone, body.on))


@router.post(
    "/registry/numbers/change",
    response_model=m.NumberChanged,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def change_number(body: m.NewNumberIn, user: FamilyRemover, store: Store):
    """Correct a wrong digit in a family's number, keeping their children and their history.

    Needs the same permission as removing a family: it moves every record the number holds,
    and getting it wrong a second time hands the family's codes to another stranger.
    """
    return _done(registration.change_number(store, user, body.phone, body.new_phone))


@router.post("/registry/numbers/language", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED})
def set_language(body: m.LanguageIn, user: Registrar, store: Store):
    """The language the chatbot writes to this family in. A family who cannot read the language
    they are stuck in cannot be told the words that change it, so staff have the switch too."""
    return _done(registration.set_language(store, user, body.phone, body.language))


@router.post(
    "/registry/children",
    response_model=m.ChildAdded,
    status_code=status.HTTP_201_CREATED,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def add_child(body: m.AddChildIn, user: Registrar, store: Store):
    return _done(registration.add_child(store, user, body.family, body.child.model_dump(), body.confirm_duplicate))


@router.patch(
    "/registry/children/{child_id}",
    response_model=m.Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED, **DUPLICATE},
)
def edit_child(child_id: str, body: m.EditChildIn, user: Registrar, store: Store):
    """Correct a child's name, date of birth or MR number."""
    return _done(
        registration.edit_child(store, user, body.family, child_id, body.child.model_dump(), body.confirm_duplicate)
    )


# One child: their own sign-in code, further MR numbers, the same child as another (child_codes.py).


@router.post(
    "/registry/children/{child_id}/code",
    response_model=m.CodesIssued,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def new_child_code(child_id: str, body: m.ChildIdIn, user: Registrar, store: Store):
    """A fresh 24-hour code for this child: lost, not used in time, or a new phone."""
    return _done(registration.new_child_code(store, user, body.family, child_id))


@router.post(
    "/registry/children/{child_id}/mrs", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def add_child_mr(child_id: str, body: m.ChildMrIn, user: Registrar, store: Store):
    """Another MR number for this child."""
    return _done(registration.add_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/mrs/remove",
    response_model=m.Ok,
    tags=["registry"],
    responses={**SIGNED_IN, **REFUSED},
)
def remove_child_mr(child_id: str, body: m.ChildMrIn, user: Registrar, store: Store):
    return _done(registration.remove_child_mr(store, user, body.family, child_id, body.mr))


@router.post(
    "/registry/children/{child_id}/link", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def link_child(child_id: str, body: m.ChildLinkIn, user: Registrar, store: Store):
    """Mark this child as the same child as another record (a link only: nothing is merged)."""
    return _done(registration.link_child(store, user, body.family, child_id, body.same_as))


@router.post(
    "/registry/children/{child_id}/unlink", response_model=m.Ok, tags=["registry"], responses={**SIGNED_IN, **REFUSED}
)
def unlink_child(child_id: str, body: m.ChildIdIn, user: Registrar, store: Store):
    return _done(registration.unlink_child(store, user, body.family, child_id))


# ---- hospital announcements (src/shalamar/announcements.py) ---------------------------------


@router.get("/announcements", response_model=list[m.AnnouncementRow], tags=["announcements"], responses=SIGNED_IN)
def announcement_history(user: Announcer, store: Store):
    """The notices sent, newest first, with how many families each reached."""
    return announcements.history(store)


@router.get("/announcements/recipients", response_model=m.Recipients, tags=["announcements"], responses=SIGNED_IN)
def announcement_recipients(user: Announcer, store: Store):
    """The families and children a notice can be sent to."""
    return announcements.recipients(store)


@router.post(
    "/announcements/preview",
    response_model=m.AnnouncementReach,
    tags=["announcements"],
    responses={**SIGNED_IN, **REFUSED},
)
def announcement_preview(body: m.AudienceIn, user: Announcer, store: Store):
    """How many families a notice would reach now, and why any would not."""
    return _done(announcements.preview(store, body.audience, body.family, body.child_id))


@router.post(
    "/announcements",
    response_model=m.AnnouncementSent,
    status_code=status.HTTP_201_CREATED,
    tags=["announcements"],
    responses={**SIGNED_IN, **REFUSED},
)
def send_announcement(body: m.AnnouncementIn, user: Announcer, store: Store):
    """Send a notice now."""
    return _done(announcements.send(store, user, body.kind, body.text, body.audience, body.family, body.child_id))


# ---- triage cases ---------------------------------------------------------------------------


def _calls(request: Request) -> plug.Calls:
    """The plugged-in chatbots' hooks (src/shalamar/cases.py); none when the server has none."""
    return getattr(request.app.state, "calls", None) or plug.Calls([])


Calls = Annotated[plug.Calls, Depends(_calls)]


def _case(case_id: str, user: dict = Depends(_signed_in), store=Depends(_store)) -> cases.Case:
    """A case of a programme this staff member works in, named by its case number (P-0001) or,
    from before, a paediatric check's own id; or 404. Asked only of a signed-in staff member,
    after their role (each endpoint names `user` first), so a refusal never says whether it
    exists."""
    found = cases.resolve(store, case_id)
    if found is None or found.programme not in programmes.of_staff(user):
        raise Problem(404, "No such case.")
    return found


Case = Annotated[cases.Case, Depends(_case)]
NO_CASE: Responses = {404: {"model": m.ApiError}}


def _paediatric(case: Case) -> str:
    """A paediatric case's own check (its tools: the path, check-ins, medicine, moving a check,
    clinician triage); another programme's case is not one (404)."""
    if case.programme != programmes.PAEDIATRICS:
        raise Problem(404, "No such case.")
    return case.ref


PaediatricCase = Annotated[str, Depends(_paediatric)]


def _described(programme: str) -> plug.Description:
    return next(d for d in programmes.described() if d.programme == programme)


def _family_of(store, calls: plug.Calls, case: cases.Case) -> str:
    """Another programme's case's family, for its entries in the Audit Log (a paediatric case's
    is found from its child, as before)."""
    if case.programme == programmes.PAEDIATRICS:
        return ""
    reach = _reach(store, calls, case)
    return reach.household if reach else ""


def _reach(store, calls: plug.Calls, case: cases.Case) -> cases.Reach | None:
    try:
        return cases.reach(store, calls, case)
    except plug.Calls.Failed as exc:
        raise Problem(503, "That chatbot is not answering just now: please try again.") from exc


def _child_of(store, case_id: str) -> str:
    row = store.db.execute("SELECT child_id FROM assessment WHERE id=?", (case_id,)).fetchone()
    return row["child_id"] if row else ""


@router.get("/cases", response_model=list[m.CaseSummary], tags=["cases"], responses=SIGNED_IN)
def case_list(user: CaseReader, store: Store, engine: Engine, calls: Calls):
    """Every conversation of the programmes this staff member works in, newest first: initials
    and a case number only (src/shalamar/programmes.py)."""
    return programmes.case_list(store, engine, user) + cases.plugged_rows(store, calls, user)


@router.get(
    "/cases/{case_id}",
    response_model=m.CaseDetail | m.SharedCase,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE},
)
def case(user: CaseReader, case: Case, store: Store, engine: Engine, calls: Calls):
    """A paediatric case: its path, conversation, check-ins and the child's profile. Another
    programme's: its chatbot's own account of it, in the shared shape (src/shalamar/cases.py).
    Reading it is recorded here, by the server, so a record fetched without the portal (straight
    from the API) is in the Audit Log too; once per person per case every half hour, so a page
    refreshing it every few seconds does not fill the log (store.audit_viewed)."""
    if case.programme != programmes.PAEDIATRICS:
        try:
            shared = cases.plugged_case(store, calls, case)
        except plug.Calls.Failed as exc:
            raise Problem(503, "That chatbot is not answering just now: please try again.") from exc
        if shared is None:
            raise Problem(404, "No such case.")
        _record_view(store, user, case)
        return shared
    _record_view(store, user, case)
    case_id = case.ref
    out = admin.path(engine, store, case_id) or {}
    child = store.db.execute(
        """SELECT c.label, c.emr_id FROM assessment a JOIN child c ON c.id = a.child_id WHERE a.id=?""", (case_id,)
    ).fetchone()
    where = admin._where(store, case_id)
    out["patient"] = {
        "name": child["label"] if child else "",
        "mr": child["emr_id"] if child else None,
        "who": staff_actions.who("phone", (where[2] or "") if where else ""),
    }
    return out


def _record_view(store, user, case: cases.Case) -> None:
    """Opening a case, in the Audit Log by its case number and programme (IDs only)."""
    paediatric = case.programme == programmes.PAEDIATRICS
    where = admin._where(store, case.ref) if paediatric else None
    store.audit_viewed(
        user["username"],
        f"{case.number} {case.programme}",
        channel=(where[1] or "") if where else "",
        sender_id=(where[2] or "") if where else "",
        child_id=_child_of(store, case.ref) if paediatric else "",
    )


@router.post("/cases/{case_id}/views", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE})
def case_viewed(user: CaseReader, case: Case, store: Store):
    """A staff member opened the case: access to a patient's record, recorded with who it was.
    (Reading the case records it too; this stays for pages that open a case without reading it.)"""
    _record_view(store, user, case)
    return {"ok": True}


@router.get("/flowchart", response_model=m.Flowchart, tags=["cases"], responses=SIGNED_IN)
def flowchart(user: CaseReader, engine: Engine):
    return admin.graph(engine)


@router.get("/guideline-help", response_model=dict[str, m.GuidelineHelp], tags=["cases"], responses=SIGNED_IN)
def guideline_help(user: CaseReader, engine: Engine):
    """For each question, where it comes from in the IMNCI booklet (the "?" beside it)."""
    return admin.guideline_help(engine)


@router.get("/staff-messages", response_model=list[m.StaffMessage], tags=["cases"], responses=SIGNED_IN)
def staff_messages(user: CaseReader, programme: str = programmes.PAEDIATRICS):
    """The agreed messages staff may send a family of this programme when they stop the chatbot
    (each chatbot's own, from its description)."""
    if programme not in programmes.of_staff(user):
        return []
    return [dict(m) for m in _described(programme).staff_messages]


@router.post(
    "/cases/{case_id}/stop", response_model=m.Sent, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_stop(user: CaseActor, case: Case, body: m.StopIn, store: Store, calls: Calls):
    """Stop the chatbot for this family: their later messages are kept, not answered
    (the paediatric chatbot still answers emergencies). Optionally send one of the agreed messages."""
    reach = _reach(store, calls, case)
    return _done(staff_actions.stop(store, case, reach, _described(case.programme), body.message, by=user["name"]))


@router.post(
    "/cases/{case_id}/messages", response_model=m.Sent, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_send(user: CaseActor, case: Case, body: m.SendIn, store: Store, calls: Calls):
    reach = _reach(store, calls, case)
    return _done(staff_actions.send(store, case, reach, _described(case.programme), body.message, by=user["name"]))


@router.post(
    "/cases/{case_id}/resume", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def case_resume(user: CaseActor, case: Case, store: Store, calls: Calls):
    reach = _reach(store, calls, case)
    return _done(staff_actions.resume(store, case, reach, _described(case.programme), by=user["name"]))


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
def doctor_end(user: CaseActor, case: Case, store: Store, engine: Engine, calls: Calls):
    """The family's replies go back to the chatbot."""
    reach = _reach(store, calls, case)
    return _done(staff_actions.doctor_end(store, case, reach, by=user["name"], rules=engine.rules))


@router.post(
    "/cases/{case_id}/checkin-now", response_model=m.Ok, tags=["cases"], responses={**SIGNED_IN, **NO_CASE, **REFUSED}
)
def checkin_now(user: CaseActor, case_id: PaediatricCase, store: Store):
    """Bring a waiting check-in forward to now: staff checking on a family early."""
    waiting = [c for c in store.checkins_for(case_id) if c["status"] == "scheduled"]
    if not waiting:
        raise Problem(400, "No check-in is waiting for this conversation.")
    store.update_checkin(waiting[-1]["id"], due_at=auth.stamp())
    store.audit("checkin_brought_forward", detail=f"{case_id} by {user['username']}")
    return {"ok": True}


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
    return _done(assign.take(store, user, case, family=_family_of(store, calls, case)))


@router.post(
    "/cases/{case_id}/assignment/review",
    response_model=m.AssignmentView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def review(user: CaseReviewer, case: Case, body: m.ReviewIn, store: Store, calls: Calls):
    return _done(assign.review(store, user, case, body.note, family=_family_of(store, calls, case)))


@router.post(
    "/cases/{case_id}/move",
    response_model=m.MoveView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def move_case(user: CaseMover, case_id: PaediatricCase, body: m.MoveIn, store: Store):
    """Put a finished check on the right child, when the wrong one was picked.

    Only within the same family, and never onto the child it is already on. The move goes
    into the Audit Log and the case shows where it came from, so a clinical record is
    corrected in the open rather than quietly rewritten.
    """
    try:
        return movecase.move(store, user, case_id, body.child_id)
    except movecase.Refused as why:
        raise HTTPException(status_code=409, detail=str(why)) from why


@router.get("/cases/{case_id}/study", response_model=m.StudyView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE})
def study_view(user: CaseReader, case_id: PaediatricCase, store: Store):
    """The parent's own words, the chatbot's result and the doctor's own triage and findings."""
    return study.view(store, user, case_id)


@router.post(
    "/cases/{case_id}/study",
    response_model=m.StudyView,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def study_save(user: CaseReader, case_id: PaediatricCase, body: m.DoctorFindingsIn, store: Store):
    """The doctor's own triage and what they found (doctors only: review_cases)."""
    return _done(study.save(store, user, case_id, body.colour, body.findings, body.outcome))


@router.get(
    "/cases/{case_id}/medicine", response_model=m.MedicineView, tags=["cases"], responses={**SIGNED_IN, **NO_CASE}
)
def medicine_view(user: CaseReader, case_id: PaediatricCase, store: Store, engine: Engine):
    return medicine.view(store, engine, user, case_id)


@router.post(
    "/cases/{case_id}/medicine",
    response_model=m.MedicineView,
    status_code=status.HTTP_201_CREATED,
    tags=["cases"],
    responses={**SIGNED_IN, **NO_CASE, **REFUSED},
)
def medicine_start(user: Prescriber, case_id: PaediatricCase, body: m.MedicineIn, store: Store, engine: Engine):
    """Reminders for a prescribed medicine (Medical Officer or PG Trainee and above). The family
    is told the medicine and its precautions at once."""
    return _done(medicine.start(store, engine, user, case_id, body.course.model_dump()))


@router.post(
    "/medicine/{course_id}/stop", response_model=m.MedicineView, tags=["cases"], responses={**SIGNED_IN, **REFUSED}
)
def medicine_stop(course_id: str, user: Prescriber, store: Store, engine: Engine):
    """The family is told the doctor has stopped the reminders."""
    return _done(medicine.stop(store, engine, user, course_id))


# ---- the audit log (administrators; the MS, Heads of Department and Director of Nursing) ------


class AuditQuery(m.Input):
    start: str | None = Field(default=None, max_length=25, description="From this moment (ISO), inclusive.")
    end: str | None = Field(default=None, max_length=25, description="Before this moment (ISO).")
    tab: m.AuditTab = ""
    category: str = Field(default="", max_length=20)
    who: str = Field(default="", max_length=200)
    q: str = Field(default="", max_length=200)
    limit: int = Field(default=5000, ge=1, le=10000)


def _audit(store, engine, f: AuditQuery) -> list[dict]:
    return audit_log.rows(store, engine, f.start, f.end, f.limit)


@router.get("/audit", response_model=m.AuditPage, tags=["audit"], responses=SIGNED_IN)
def audit(user: AuditReader, store: Store, engine: Engine, f: Annotated[AuditQuery, Query()]):
    """Newest first. The date range is asked of the database; the other filters of what it gives."""
    period = _audit(store, engine, f)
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
def audit_export(user: AuditExporter, store: Store, engine: Engine, f: Annotated[AuditQuery, Query()]):
    """What the page shows, as a spreadsheet. Administrators only, and recorded."""
    entries = audit_log.matching(_audit(store, engine, f), tab=f.tab, category=f.category, who=f.who, q=f.q)
    store.audit("audit_exported", detail=f"{len(entries)} entries by {user['username']}", actor=user["username"])
    return RawResponse(
        audit_log.to_csv(entries),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="audit-log-{auth.stamp()[:10]}.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/study/export.csv",
    tags=["audit"],
    response_class=RawResponse,
    responses={**SIGNED_IN, 200: {"content": {"text/csv": {}}, "description": "One row per check, de-identified."}},
)
def study_export_csv(user: AuditExporter, store: Store, engine: Engine):
    """Case data, de-identified: one row per check, study codes instead of names, no phone
    numbers or free text from families (src/shalamar/study_export.py). Administrators only,
    and recorded."""
    text = study_export.to_csv(store.db, list(engine.signs))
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


def install(app: FastAPI, conv, cookie_secure: bool) -> None:
    """Add the API to the server; before any catch-all route, which would otherwise answer first."""
    app.state.conv, app.state.cookie_secure = conv, cookie_secure
    app.include_router(router)
    app.add_exception_handler(Problem, _problem)
    app.add_exception_handler(RequestValidationError, _malformed)
