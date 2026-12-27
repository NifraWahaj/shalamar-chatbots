"""
The one address Shalamar's own system calls: /api/integration/v1.

Their front desk already types a child into Shalamar's system. Without this they would then
have to find the same child on our pages to read out the code, which is the kind of double
work that gets a pilot abandoned. So: their system sends us an **MR number** and gets back a
fresh code for that child and the WhatsApp link that carries it - exactly what New code does
on the Patient Registry.

It cannot return a code the child already has: codes are kept only as hashes, so there is
nothing to read back. It issues a new one, which retires the old one - and that is why a child
who is **already using the chatbot** is refused rather than given one. Issuing a code clears
their access until the parent sends the new one, so a patient screen reopened at the desk
would otherwise cut a family off in the middle of an illness.

What is deliberately *not* here: anything about the child beyond their name, and any way to
list children. One MR number in, one code out. A key that leaked would let someone fetch codes
for MR numbers they already knew, and nothing else.

How it is guarded:

- **A key in the `X-API-Key` header** (src/shalamar/api_key.py). No key, a wrong key or a
  switched-off key all get the same 401 and nothing else.
- **60 requests a minute per key**, then 429. Enough for a busy front desk, not enough to walk
  through a range of MR numbers.
- **Every call is in the Audit Log**, named for the key's holder, so Shalamar can see exactly
  what their system fetched and when - including calls for an MR number we do not have, and
  calls for a child who needed no code.
- **No caching**, on an answer or a refusal: a code must not sit in a proxy.
- Served over the same HTTPS as the staff pages, which on the live system are reachable only
  from Shalamar's own network.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from shalamar import api_key
from shalamar_paediatrics import child_codes
from shalamar_paediatrics.description import PROGRAMME
from shalamar_paediatrics.staff import child_records

PREFIX = "/api/integration/v1"


def _no_store_dep(response: Response) -> None:
    """A code must never sit in a proxy or a browser cache, on an answer or a refusal."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix=PREFIX, dependencies=[Depends(_no_store_dep)])


class Problem(Exception):
    def __init__(self, status_code: int, error: str):
        self.status_code, self.body = status_code, {"error": error}


class CodeOut(BaseModel):
    mr: str = Field(description="The MR number that was asked for.")
    child: str = Field(description="The child's name, so the front desk can check it is the right one.")
    code: str = Field(description="The six-digit code the parent sends on WhatsApp.")
    hours: int = Field(description="How many hours the code is good for.")
    qr_url: str = Field(description="The wa.me link that opens WhatsApp with the code typed in.")


def _store(request: Request) -> Any:
    """The paediatric chatbot's store, over the platform's (its children and their codes)."""
    return request.app.state.calls.bots[PROGRAMME].bot.conv.store


def _caller(request: Request, key: Annotated[str | None, Header(alias=api_key.HEADER)] = None) -> dict[str, Any]:
    """Whose key this is. Everything that is not a live key is one answer: 401."""
    store = _store(request)
    who = api_key.holder(store, key)
    if who is None:
        raise Problem(401, "A valid API key is required.")
    if not request.app.state.api_limit.allows(who["id"]):
        raise Problem(429, f"At most {api_key.PER_MINUTE} requests a minute.")
    store.api_key_used(who["id"])
    return who


Caller = Annotated[dict[str, Any], Depends(_caller)]


@router.post("/children/{mr}/code", response_model=CodeOut, tags=["integration"])
def child_code(mr: str, request: Request, caller: Caller) -> Any:
    """A fresh code for this child. Their name comes back too, so the front desk can see they
    have the right child before reading the code out.

    POST, not GET, because this *issues* a code: the previous one stops working. A GET that
    quietly did that could be repeated by a browser, a proxy or a retry and cut a family off.

    A child already using the chatbot is refused with 409 rather than given a new code. Issuing
    one would clear their access until the parent sent the new code, so a screen reopened at
    the desk would silently lock a family out mid-illness.
    """
    store = _store(request)
    child_id = store.child_with_mr(mr)
    kid = store.get_child(child_id) if child_id else None
    if kid is None:
        # An MR number no child has: not kept (it is no family's to keep).
        store.audit("integration_code_missed", detail=f"for {caller['name']}")
        raise Problem(404, "No child with that MR number.")
    if store.child_usable(kid.id):
        store.audit("integration_code_not_needed", child_id=kid.id, detail=f"{{words}} for {caller['name']}", words=mr)
        raise Problem(409, "That child is already using the chatbot. No code is needed.")
    phones = store.family_phones(kid.household_id)
    if not phones:
        raise Problem(404, "That child's family has no registered number.")
    made = child_records.new_child_code(
        store, {"name": caller["name"], "username": "shalamar"}, phones[0]["phone"], kid.id
    )
    if made.get("error"):
        raise Problem(404, made["error"])
    store.audit("integration_code_fetched", child_id=kid.id, detail=f"{{words}} for {caller['name']}", words=mr)
    return {
        "mr": mr,
        "child": kid.label,
        "code": made["code"],
        "hours": made["code_hours"],
        "qr_url": child_codes.qr_url(made["code"]),
    }


def _problem(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, Problem):
        raise exc
    headers = {"Cache-Control": "no-store"}
    if exc.status_code == 401:
        # Tell an honest caller which header is missing, without naming a scheme a browser
        # would then pop a sign-in box for.
        headers["WWW-Authenticate"] = f'ApiKey realm="shalamar", header="{api_key.HEADER}"'
    return JSONResponse(exc.body, status_code=exc.status_code, headers=headers)


def install(app: FastAPI) -> None:
    """Add the integration API to the staff pages' server, with its own rate limit."""
    app.state.api_limit = api_key.Limit()
    app.include_router(router)
    app.add_exception_handler(Problem, _problem)
