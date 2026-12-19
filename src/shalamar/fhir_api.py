"""
A FHIR R4 endpoint Shalamar's system can read from, guarded the SMART way: /fhir.

src/shalamar/fhir.py already turns one check into a FHIR Bundle, and an administrator can
download it from the case page. That covers "another system *could* read this". It does not
cover "another system *does* read this, by itself, overnight, without a person clicking
Export" - which is what connecting to an EMR actually means, and what Shalamar asked for.

This is that: the Bundles served over HTTP, with the discovery documents a FHIR client looks
for and an OAuth2 token in front of them.

What a caller does
------------------

    POST /fhir/token          grant_type=client_credentials&scope=system/Encounter.rs
    X-API-Key: shal_...                 ->  {"access_token": "...", "expires_in": 900, ...}

    GET  /fhir/Encounter/<id>           ->  the whole check as a Bundle
    Authorization: Bearer ...

    GET  /fhir/Patient/<id>             ->  the child
    GET  /fhir/Encounter?patient=<id>   ->  that child's checks, as a searchset Bundle
    GET  /fhir/metadata                 ->  what this server supports (CapabilityStatement)
    GET  /fhir/.well-known/smart-configuration

What conforms, and what does not
--------------------------------

Said plainly, because a half-claim about conformance is worse than none.

  * **FHIR R4 resources and Bundles** - yes, the same ones the export already produces, and
    the ids are the ids in those Bundles.
  * **CapabilityStatement and SMART discovery** - yes, so a client can find its way in
    without being told anything by hand.
  * **OAuth2 client_credentials with system scopes, short-lived bearer tokens** - yes.
  * **SMART Backend Services `private_key_jwt`** - NO. The spec has the client sign a JWT
    with its own key and register a JWKS; we take a pre-shared key instead, which is
    ordinary OAuth2 rather than the SMART profile. Doing it properly needs a JWT library
    this project does not carry, and inventing the signature checking by hand would be a
    worse idea than being honest about the gap. `token_endpoint_auth_methods_supported` in
    the discovery document says so, so a client is never misled.
  * **Writing, or any resource not listed here** - no. This is read-only, deliberately.

Everything else is as the integration API: one key per caller, a rate limit, every call in
the Audit Log named for the key's holder, nothing cached.
"""

from __future__ import annotations

import json
import secrets
import time
from typing import Annotated, Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse

from shalamar import api_key, fhir

PREFIX = "/fhir"
# Short, because a token is cheap to ask for again and a leaked one should die quickly.
TOKEN_SECONDS = 900
# Read and search, on the two resources a Bundle is fetched by. "system/" rather than
# "patient/": there is no user here, this is one system reading another.
SCOPES = ("system/Patient.rs", "system/Encounter.rs", "system/*.rs")


class Problem(Exception):
    """A refusal, given back as a FHIR OperationOutcome so a FHIR client understands it."""

    def __init__(self, status_code: int, code: str, text: str):
        self.status_code = status_code
        self.body = {
            "resourceType": "OperationOutcome",
            "issue": [{"severity": "error", "code": code, "diagnostics": text}],
        }


def _no_store(response: Response) -> None:
    """A patient record must not sit in a proxy, on an answer or a refusal."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix=PREFIX, dependencies=[Depends(_no_store)])


def _store(request: Request) -> Any:
    return request.app.state.conv.store


def _engine(request: Request) -> Any:
    return request.app.state.conv.engine


class Tokens:
    """The tokens handed out, in memory.

    In memory on purpose: there is one server, a token lasts fifteen minutes, and a restart
    costing a caller one extra token request is a better trade than another table to keep
    and to clean up. Nothing is stored that could not be asked for again.
    """

    def __init__(self) -> None:
        self._live: dict[str, dict] = {}

    def issue(self, holder: dict, scopes: list[str]) -> str:
        self._sweep()
        token = secrets.token_urlsafe(32)
        self._live[token] = {
            "key_id": holder["id"],
            "name": holder.get("name", ""),
            "scopes": scopes,
            "until": time.time() + TOKEN_SECONDS,
        }
        return token

    def holder(self, token: str | None) -> dict | None:
        self._sweep()
        found = self._live.get(token or "")
        return found if found and found["until"] > time.time() else None

    def _sweep(self) -> None:
        now = time.time()
        for token in [t for t, v in self._live.items() if v["until"] <= now]:
            self._live.pop(token, None)


def _granted(wanted: str) -> list[str]:
    """The scopes asked for that we actually grant. Anything unknown is dropped rather than
    refused, as OAuth2 expects, and the answer says what was granted."""
    asked = [s for s in (wanted or "").replace(",", " ").split() if s]
    if not asked:
        return ["system/*.rs"]
    return [s for s in asked if s in SCOPES]


def _allows(scopes: list[str], resource: str) -> bool:
    return "system/*.rs" in scopes or f"system/{resource}.rs" in scopes


def _caller(request: Request, authorization: Annotated[str | None, Header()] = None) -> dict:
    """Whose token this is. Everything that is not a live token is one answer: 401."""
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else None
    who = request.app.state.fhir_tokens.holder(token)
    if who is None:
        raise Problem(401, "login", "A valid bearer token is required. Get one from POST /fhir/token.")
    if not request.app.state.api_limit.allows(who["key_id"]):
        raise Problem(429, "throttled", f"At most {api_key.PER_MINUTE} requests a minute.")
    return who


Caller = Annotated[dict, Depends(_caller)]


def _hex(resource_id: str) -> str:
    """A FHIR id back to the database id it was made from: the same value without dashes."""
    return (resource_id or "").replace("-", "").lower()


def _seen(store, who: dict, what: str, detail: str) -> None:
    store.audit("fhir_read", detail=f"{what} {detail}", actor=who.get("name") or "a FHIR client")


# --------------------------------------------------------------------------- discovery


@router.get("/.well-known/smart-configuration", tags=["fhir"])
def smart_configuration(request: Request) -> dict:
    """How a SMART client finds the token endpoint and what it may ask for."""
    base = str(request.base_url).rstrip("/") + PREFIX
    return {
        "issuer": base,
        "token_endpoint": f"{base}/token",
        "grant_types_supported": ["client_credentials"],
        # Named honestly: this is NOT the private_key_jwt the SMART Backend Services profile
        # requires, so a client that needs the profile can tell before it tries.
        "token_endpoint_auth_methods_supported": ["client_secret_basic"],
        "scopes_supported": list(SCOPES),
        "capabilities": ["client-confidential-symmetric", "permission-v2"],
        "code_challenge_methods_supported": [],
    }


@router.get("/metadata", tags=["fhir"])
def capability_statement(request: Request) -> dict:
    """What this server supports, in FHIR's own words."""
    base = str(request.base_url).rstrip("/") + PREFIX
    read_search = [{"code": "read"}, {"code": "search-type"}]
    return {
        "resourceType": "CapabilityStatement",
        "status": "active",
        "date": "2025-11-13",
        "publisher": "Shalamar Hospital paediatric triage",
        "kind": "instance",
        "implementation": {"description": "Shalamar paediatric WhatsApp triage", "url": base},
        "fhirVersion": "4.0.1",
        "format": ["application/fhir+json"],
        "rest": [
            {
                "mode": "server",
                "documentation": "Read only. One check is an Encounter; fetching it returns the whole Bundle.",
                "security": {
                    "service": [
                        {
                            "coding": [
                                {"system": "http://hl7.org/fhir/restful-security-service", "code": "SMART-on-FHIR"}
                            ]
                        }
                    ],
                    "extension": [
                        {
                            "url": "http://fhir-registry.smarthealthit.org/StructureDefinition/oauth-uris",
                            "extension": [{"url": "token", "valueUri": f"{base}/token"}],
                        }
                    ],
                },
                "resource": [
                    {"type": "Patient", "interaction": [{"code": "read"}]},
                    {
                        "type": "Encounter",
                        "interaction": read_search,
                        "searchParam": [{"name": "patient", "type": "reference"}],
                    },
                ],
            }
        ],
    }


# --------------------------------------------------------------------------- the token


async def _form(request: Request) -> dict[str, str]:
    """The posted fields.

    OAuth2 sends them form-encoded, which is what a FHIR client will do. Read here rather
    than through FastAPI's Form, which pulls in python-multipart for a body that is not
    multipart at all; JSON is accepted too, because it costs two lines and someone testing
    with curl will reach for it.
    """
    raw = (await request.body()).decode("utf-8", "replace")
    if (request.headers.get("content-type") or "").startswith("application/json"):
        try:
            loaded = json.loads(raw or "{}")
        except ValueError:
            return {}
        return {str(k): str(v) for k, v in loaded.items()} if isinstance(loaded, dict) else {}
    return dict(parse_qsl(raw))


@router.post("/token", tags=["fhir"])
async def token(
    request: Request,
    key: Annotated[str | None, Header(alias=api_key.HEADER)] = None,
) -> dict:
    """An access token, for a caller holding one of Shalamar's API keys."""
    posted = await _form(request)
    grant_type, scope = posted.get("grant_type", ""), posted.get("scope", "")
    if grant_type != "client_credentials":
        raise Problem(400, "invalid", "Only grant_type=client_credentials is supported.")
    who = api_key.holder(_store(request), key)
    if who is None:
        raise Problem(401, "login", f"A valid key in the {api_key.HEADER} header is required.")
    granted = _granted(scope)
    if not granted:
        raise Problem(400, "invalid", f"None of those scopes are granted here. Available: {' '.join(SCOPES)}.")
    issued = request.app.state.fhir_tokens.issue(who, granted)
    _store(request).audit("fhir_token_issued", detail=" ".join(granted), actor=who.get("name", ""))
    return {
        "access_token": issued,
        "token_type": "Bearer",
        "expires_in": TOKEN_SECONDS,
        "scope": " ".join(granted),
    }


# --------------------------------------------------------------------------- the records


@router.get("/Patient/{patient_id}", tags=["fhir"])
def read_patient(who: Caller, patient_id: str, request: Request) -> dict:
    """One child, as the Patient resource in their Bundles."""
    if not _allows(who["scopes"], "Patient"):
        raise Problem(403, "forbidden", "This token does not carry system/Patient.rs.")
    store = _store(request)
    child = store.get_child(_hex(patient_id))
    if child is None:
        raise Problem(404, "not-found", "No such patient.")
    latest = store.history(child.id, limit=1)
    if not latest:
        raise Problem(404, "not-found", "That child has no completed check to build a record from.")
    whole = fhir.bundle(_engine(request), store, latest[0].id)
    patient = next(
        (e["resource"] for e in (whole or {}).get("entry", []) if e["resource"]["resourceType"] == "Patient"),
        None,
    )
    if patient is None:
        raise Problem(404, "not-found", "No such patient.")
    _seen(store, who, "Patient", child.id)
    return patient


@router.get("/Encounter/{encounter_id}", tags=["fhir"])
def read_encounter(who: Caller, encounter_id: str, request: Request) -> dict:
    """One check, whole: the Encounter and everything that hangs off it, as a Bundle.

    A FHIR read would normally give back the one resource. This gives the Bundle, because a
    triage check is only meaningful with its answers and its classifications beside it, and
    the alternative is a client making a dozen calls to rebuild what we already assemble.
    The CapabilityStatement says so rather than leaving it to be discovered.
    """
    if not _allows(who["scopes"], "Encounter"):
        raise Problem(403, "forbidden", "This token does not carry system/Encounter.rs.")
    store = _store(request)
    whole = fhir.bundle(_engine(request), store, _hex(encounter_id))
    if whole is None:
        raise Problem(404, "not-found", "No such encounter.")
    _seen(store, who, "Encounter", _hex(encounter_id))
    return whole


@router.get("/Encounter", tags=["fhir"])
def search_encounters(who: Caller, request: Request, patient: str = "") -> dict:
    """Every completed check for one child, as a searchset Bundle."""
    if not _allows(who["scopes"], "Encounter"):
        raise Problem(403, "forbidden", "This token does not carry system/Encounter.rs.")
    if not patient:
        raise Problem(400, "invalid", "A patient is required: /fhir/Encounter?patient=<id>.")
    store = _store(request)
    child_id = _hex(patient.rsplit("/", 1)[-1])
    checks = store.history(child_id, limit=50)
    _seen(store, who, "Encounter?patient", f"{child_id} ({len(checks)})")
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(checks),
        "entry": [
            {"resource": e["resource"]}
            for check in checks
            for e in (fhir.bundle(_engine(request), store, check.id) or {}).get("entry", [])
            if e["resource"]["resourceType"] == "Encounter"
        ],
    }


def _problem(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, Problem):
        raise exc
    headers = {"Cache-Control": "no-store"}
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = 'Bearer realm="shalamar"'
    return JSONResponse(exc.body, status_code=exc.status_code, headers=headers, media_type="application/fhir+json")


def install(app: FastAPI) -> None:
    """Add the FHIR endpoint to the staff pages' server, sharing the integration rate limit."""
    app.state.fhir_tokens = Tokens()
    if not hasattr(app.state, "api_limit"):
        app.state.api_limit = api_key.Limit()
    app.include_router(router)
    app.add_exception_handler(Problem, _problem)
