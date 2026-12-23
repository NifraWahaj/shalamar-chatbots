"""
The staff pages' server: the React app (frontend/, built into frontend/dist), the typed staff
API it talks to (src/shalamar/api_v2.py), the pictures and the IMNCI booklet.

    uv run python -m shalamar.web     ->  http://127.0.0.1:8000

Every page needs a signed-in staff member with the page's permission (src/shalamar/permissions.py;
who has it is in config/access.yaml), checked here before the app is sent; the API checks
again on every request. The sign-in page is open.

Runs on FastAPI (served by uvicorn). Binds to 127.0.0.1 only (BIND_HOST; 0.0.0.0 inside a
container, where only the reverse proxy can reach it) - never directly reachable from another
machine. Before it is put behind a public address it must be served over HTTPS (set
COOKIE_SECURE=1 then), or passwords would travel in the clear.
"""

import logging
import threading
from datetime import UTC
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import Response

from shalamar import envfile  # noqa: F401 - reads .env on any OS, before anything below

# isort: split

from shalamar import (
    accounts,
    api_v2,
    cases,
    error_pages,
    health,
    integration_api,
    logs,
    permissions,
    plug,
    settings,
)
from shalamar.conversation import Conversation
from shalamar.engine import Engine
from shalamar.media import media_path
from shalamar.paediatric_description import DESCRIPTION as PAEDIATRIC_DESCRIPTION
from shalamar.paediatric_description import PROGRAMME as PAEDIATRIC
from shalamar.paths import ROOT
from shalamar.store import SQLiteStore

log = logging.getLogger("shalamar.web")  # not __name__: run as -m it is "__main__"

HOST, PORT = settings.get().bind_host, settings.get().web_port
CHANNEL = "web"
COOKIE_SECURE = settings.get().cookie_secure

REQUIRE_ENROLMENT = settings.get().require_enrolment
MEDIA_DIR = ROOT / "media"


def make_conversation(db: Path | None = None) -> Conversation:
    """The chatbot on the database named in .env (TRIAGE_DB), or `db`; everyone who talks to it
    is a registered Shalamar family."""
    return Conversation(Engine(), SQLiteStore(db) if db else SQLiteStore(), REQUIRE_ENROLMENT)


# Each page of the React app, with the permission it needs (accounts.allowed). The app draws
# whichever page the address names; its files are served under /ui/assets/.
PAGES = {
    "/admin": "view_cases",  # Triage Cases
    "/audit": "read_audit",  # Audit Log
    "/availability": "pause_chatbot",  # Chatbot availability
    "/families": "use_registry",  # Patient Registry
    "/staff": "manage_staff",  # Staff Accounts
    "/access": "manage_access",  # Roles and permissions
    "/announcements": "send_announcements",  # Hospital announcements
    "/help": "view_training",  # Help (the staff training lessons)
    "/training": "view_training",  # its old address: sent on to /help
}
# Where an account that may not read cases starts instead, the first it may open.
HOMES = ("/families", "/staff", "/announcements", "/help")
FRONTEND_DIST = settings.get().frontend_dist
# The Pakistan IMNCI chart booklet (2019), opened at a page from the "?" help.
BOOKLET = ROOT / "knowledge" / "guideline" / "pak_imnci_chartbook_2019.pdf"

MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".vtt": "text/vtt",
}
SPA_TYPES = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".map": "application/json",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
# The React pages load only their own files and talk only to this server. Styles may be
# inline: the pop-up library adds its stylesheet at run time.
SPA_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}
NOT_BUILT = (
    "<!doctype html><meta charset=utf-8><title>Not built</title>"
    "<body style='font-family:-apple-system,Segoe UI,sans-serif;padding:40px'>"
    "<h2>The staff pages have not been built</h2>"
    "<p>On the server: <code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>, then reload.</p>"
)


# The pages, the pictures and the booklet. They find the conversation and the build in the app
# they belong to (create_app), so nothing here is made when the module is imported.
router = APIRouter()


def create_app(
    conv: Conversation, *, frontend_dist: Path = FRONTEND_DIST, cookie_secure: bool = COOKIE_SECURE
) -> FastAPI:
    """The staff pages' server for this conversation: the typed API (src/shalamar/api_v2.py; its schema
    is not served, tools/export_openapi.py writes it to frontend/openapi.json), then the pages."""
    # Who can do what: the agreed file checked now, so a mistake in it stops the server starting;
    # then the live set, from this database (the Roles and permissions page saves new versions).
    permissions.agreed()
    permissions.bind(conv.store)
    permissions.policy()
    app = FastAPI(title="Shalamar Triage - staff pages", docs_url=None, redoc_url=None, openapi_url=None)
    health.install(app, "staff")
    error_pages.install(app, "staff")
    api_v2.install(app, conv, cookie_secure)
    # The one address Shalamar's own system calls, with its own key rather than a staff
    # session (src/shalamar/integration_api.py).
    integration_api.install(app)
    app.state.frontend_dist = frontend_dist
    # The plugged-in chatbots, for their cases on the staff pages (src/shalamar/cases.py): each
    # loaded on its own; one that cannot be is left out (the WhatsApp service alerts staff).
    loaded, _ = plug.load(
        plug.listed(settings.get().chatbots),
        Path(conv.store.path).parent,
        taken={PAEDIATRIC},
        taken_prefixes={PAEDIATRIC_DESCRIPTION.case_prefix},
    )
    app.state.calls = plug.Calls(loaded)
    app.include_router(router)  # after the API: its last route answers every other address
    return app


def _send(code, body, content_type="text/html; charset=utf-8", headers=None) -> Response:
    return Response(
        body, status_code=code, media_type=content_type, headers={"Cache-Control": "no-store", **(headers or {})}
    )


def _user(request: Request):
    return accounts.current(request.app.state.conv.store, request.cookies.get(api_v2.COOKIE))


def _spa(request: Request) -> Response:
    """The React app's page; it draws whichever page the address names."""
    index = request.app.state.frontend_dist / "index.html"
    if not index.is_file():
        return _send(503, NOT_BUILT)
    return _send(200, index.read_bytes(), headers=SPA_HEADERS)


def _forbidden(user) -> str:
    return error_pages.page(
        "staff",
        "This page needs a different role",
        f"You are signed in as {user['name']} ({', '.join(user.get('role_titles') or []) or 'no role'}).",
    )


@router.get("/login")
def login_page(request: Request):
    return _spa(request)


@router.get("/ui/assets/{name:path}")
def spa_asset(name: str, request: Request):
    """The app's built files. Their names change with their content, so a browser may keep
    them for good; only files inside the build's assets folder can be reached."""
    root = (request.app.state.frontend_dist / "assets").resolve()
    path = (root / name).resolve()
    kind = SPA_TYPES.get(path.suffix.lower())
    if root not in path.parents or not kind or not path.is_file():
        return _send(404, b'{"error": "not found"}', "application/json")
    return Response(
        path.read_bytes(),
        media_type=kind,
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/media/{name:path}")
def media_file(name: str):
    """A picture shown with a question: a bare filename in media/, of a known type."""
    path = media_path(name, MEDIA_DIR)
    kind = MEDIA_TYPES.get(path.suffix.lower())
    if not kind or not path.is_file():
        return _send(404, b'{"error": "not found"}', "application/json")
    return _send(200, path.read_bytes(), kind)


@router.get("/guideline/imnci-2019.pdf")
def booklet(request: Request):
    """Staff only: the booklet the rules come from."""
    if _user(request) is None:
        return _send(302, b"", headers={"Location": "/login"})
    return _send(200, BOOKLET.read_bytes(), "application/pdf")


@router.get("/{route:path}")
def page(route: str, request: Request):
    route = "/" + route.strip("/")
    if route == "/":  # the portal's own address opens on Triage Cases, signed in or not
        return _send(302, b"", headers={"Location": "/admin"})
    if route.startswith("/cases/") and cases.CASE_NUMBER.match(route.removeprefix("/cases/")):
        # A case's own address (/cases/P-0001): opened on Triage Cases, which checks who may see it.
        return _send(302, b"", headers={"Location": "/admin?id=" + quote(route.removeprefix("/cases/"))})
    if route not in PAGES:
        return error_pages.respond(request, "staff", 404)
    user = _user(request)
    if user is None:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return _send(302, b"", headers={"Location": "/login?next=" + quote(target)})
    if not accounts.allowed(user, PAGES[route]):
        # The portal opens on Triage Cases: an account that may not read cases goes to its own first page.
        home = next((p for p in HOMES if accounts.allowed(user, PAGES[p])), None) if route == "/admin" else None
        if home:
            return _send(302, b"", headers={"Location": home})
        return _send(403, _forbidden(user))
    return _spa(request)


# ----------------------------------------------------------------------
# Background jobs, while the staff pages run
# ----------------------------------------------------------------------


def watch_quiet(conv: Conversation, every: float = 60.0) -> None:
    """Alert staff when a family goes quiet part-way through a check (no message for 30
    minutes, within the last day), the same rule as "Needs attention"."""
    import time
    from datetime import datetime, timedelta

    while True:
        try:
            now = datetime.now(UTC)
            lo = (now - timedelta(hours=24)).isoformat(timespec="seconds")
            hi = (now - timedelta(minutes=30)).isoformat(timespec="seconds")
            rows = conv.store.db.execute(
                """SELECT channel, sender_id, child_id, assessment_id FROM conversation
                    WHERE stage IN ('opening', 'asking') AND assessment_id IS NOT NULL
                      AND updated_at BETWEEN ? AND ?""",
                (lo, hi),
            ).fetchall()
            for r in rows if not conv.paused_all() else []:
                if conv.stopped(r["channel"], r["sender_id"]):
                    continue
                conv.store.add_alert(
                    "quiet",
                    "A family went quiet part-way through a check",
                    level="warn",
                    detail=conv._who(r["sender_id"], r["child_id"]),
                    assessment_id=r["assessment_id"],
                    child_id=r["child_id"],
                    sender_id=r["sender_id"],
                    key=f"quiet:{r['assessment_id']}",
                    programme=PAEDIATRIC,
                )
        except Exception as exc:
            log.exception("the quiet-family check failed", extra={"error": str(exc)})
        time.sleep(every)


def main() -> None:
    """Run the staff pages (uv run shalamar-web, or python -m shalamar.web)."""
    import uvicorn

    logs.setup("web")
    conv = make_conversation()
    app = create_app(conv)
    if not conv.store.staff_list():
        log.warning(
            'no staff accounts yet: create the first with tools/staff.py add <username> "<Full name>" system_admin'
        )
    log.info("staff pages starting", extra={"url": f"http://localhost:{PORT}"})
    threading.Thread(target=watch_quiet, args=(conv,), daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", log_config=None)


if __name__ == "__main__":
    main()
