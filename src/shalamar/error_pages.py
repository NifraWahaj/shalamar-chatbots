"""
What a person sees when an address is wrong or something fails, instead of a bare
{"error": "not found"} or "Internal Server Error": a plain page with a way back.

Only a browser asking for a page gets one (Accept: text/html); the app's own requests and its
files still get JSON. The styles are all inline, so it shows even when nothing else loads.
"""

from __future__ import annotations

import logging
from html import escape

from fastapi import FastAPI, Request
from fastapi.responses import Response

log = logging.getLogger("shalamar.errors")

STYLE = (
    "body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;"
    "background:#f4f6f8;color:#15202b}"
    "main{max-width:28rem;margin:0 auto;padding:3rem 1.25rem;line-height:1.45}"
    "h1{font-size:1.4rem}.where{color:#5b6670;font-size:.9rem;margin:0}"
    ".back{display:inline-block;margin-top:.5rem;padding:.6rem 1rem;border-radius:.5rem;"
    "background:#0b6e4f;color:#fff;font-weight:600;text-decoration:none}"
)
BACK = ("Go to Triage Cases", "/admin")
# The words for each failure.
WORDS = {
    404: ("Page not found", "There is no page at this address. The link may be out of date, or mistyped."),
    500: (
        "Something went wrong",
        "This page could not be shown. Please try again in a minute. If it keeps happening, "
        "tell the system administrator.",
    ),
}


def page(title: str, text: str) -> str:
    label, href = BACK
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<meta name='robots' content='noindex, nofollow'>"
        f"<title>{escape(title)}: Shalamar Triage</title><style>{STYLE}</style></head>"
        f"<body><main><p class='where'>Shalamar Triage</p><h1>{escape(title)}</h1>"
        f"<p>{escape(text)}</p><a class='back' href='{escape(href)}'>{escape(label)}</a></main></body></html>"
    )


def wants_page(request: Request) -> bool:
    """A browser opening an address, rather than the app fetching data or a file."""
    return "text/html" in request.headers.get("accept", "")


def respond(request: Request, code: int) -> Response:
    """The page for `code` to a browser; the usual JSON to anything else."""
    headers = {"Cache-Control": "no-store"}
    if not wants_page(request):
        error = "not found" if code == 404 else "server error"
        return Response(f'{{"error": "{error}"}}', code, media_type="application/json", headers=headers)
    title, text = WORDS[code]
    return Response(page(title, text), code, media_type="text/html; charset=utf-8", headers=headers)


def install(app: FastAPI) -> None:
    """A failure nothing else handled: logged in full, and the page (or JSON) instead of a bare
    "Internal Server Error". The detail never reaches the browser."""

    async def failed(request: Request, exc: Exception) -> Response:
        log.error("a request failed", exc_info=exc, extra={"path": request.url.path})
        return respond(request, 500)

    app.add_exception_handler(Exception, failed)
