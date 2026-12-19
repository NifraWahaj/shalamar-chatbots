"""
What a person sees when an address is wrong or something fails, instead of a bare
{"error": "not found"} or "Internal Server Error": a plain page with a way back. On the families'
server it also says where to get help, since a parent may have come for a sick child.

Only a browser asking for a page gets one (Accept: text/html); the app's own requests and its
files still get JSON. Styled like the families' offline page (frontend/public-family/offline.html),
all inline, so it shows even when nothing else loads.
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
    ".urgent{background:#fdecec;border:1px solid #f3b4b4;color:#8a1c1c;border-radius:.6rem;"
    "padding:.9rem 1rem;margin-top:2rem}.urgent a{color:inherit;font-weight:700}"
)
URGENT = (
    "If your child is very unwell now, call <a href='tel:1122'>1122</a> or go to Shalamar emergency: "
    "Shalimar Link Road, Lahore. Shalamar: <a href='tel:+9242111205205'>042-111-205-205</a>."
)
# For each server: its name on the page, where "back" goes, and the words for each failure.
NAME = {"staff": "Shalamar Hospital · Paediatric Triage", "family": "Shalamar Hospital"}
BACK = {"staff": ("Go to Triage Cases", "/admin"), "family": ("Open the chatbot", "/")}
WORDS = {
    "staff": {
        404: ("Page not found", "There is no page at this address. The link may be out of date, or mistyped."),
        500: (
            "Something went wrong",
            "This page could not be shown. Please try again in a minute. If it keeps happening, "
            "tell the system administrator.",
        ),
    },
    "family": {
        404: ("Page not found", "There is no page at this address. Open the chatbot to carry on."),
        500: ("Something went wrong", "The chatbot could not answer just now. Please try again in a minute."),
    },
}


def page(site: str, title: str, text: str, back: tuple[str, str] | None = None) -> str:
    name = NAME[site]
    label, href = back or BACK[site]
    urgent = f"<p class='urgent'>{URGENT}</p>" if site == "family" else ""
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<meta name='robots' content='noindex, nofollow'>"
        f"<title>{escape(title)}: {escape(name)}</title><style>{STYLE}</style></head>"
        f"<body><main><p class='where'>{escape(name)}</p><h1>{escape(title)}</h1>"
        f"<p>{escape(text)}</p><a class='back' href='{escape(href)}'>{escape(label)}</a>{urgent}</main></body></html>"
    )


def wants_page(request: Request) -> bool:
    """A browser opening an address, rather than the app fetching data or a file."""
    return "text/html" in request.headers.get("accept", "")


def respond(request: Request, site: str, code: int) -> Response:
    """The page for `code` to a browser; the usual JSON to anything else."""
    headers = {"Cache-Control": "no-store"}
    if not wants_page(request):
        error = "not found" if code == 404 else "server error"
        return Response(f'{{"error": "{error}"}}', code, media_type="application/json", headers=headers)
    title, text = WORDS[site][code]
    return Response(page(site, title, text), code, media_type="text/html; charset=utf-8", headers=headers)


def install(app: FastAPI, site: str) -> None:
    """A failure nothing else handled: logged in full, and the page (or JSON) instead of a bare
    "Internal Server Error". The detail never reaches the browser."""

    async def failed(request: Request, exc: Exception) -> Response:
        log.error("a request failed", exc_info=exc, extra={"path": request.url.path})
        return respond(request, site, 500)

    app.add_exception_handler(Exception, failed)
