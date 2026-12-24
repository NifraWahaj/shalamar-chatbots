"""
A wrong address or a failure shows a plain page with a way back, not a bare error.

    uv run pytest tests/features/test_error_pages.py

A browser opening an address gets a page (src/shalamar/error_pages.py); the app's own requests
and its files still get JSON, which is what they read.
"""

from fastapi.testclient import TestClient

from shalamar import web

BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


def test_staff_pages(check, staff_app, monkeypatch):
    client = TestClient(staff_app, raise_server_exceptions=False)
    got = client.get("/no-such-page", headers=BROWSER)
    check("a wrong address is a 404", got.status_code, 404)
    check("shown as a page", got.headers["content-type"], "text/html; charset=utf-8")
    check("that says so", "<h1>Page not found</h1>" in got.text, True)
    check("with the way back to Triage Cases", "href='/admin'>Go to Triage Cases" in got.text, True)
    check("and no families' emergency line, on the staff portal", "1122" in got.text, False)
    check("never cached", got.headers["cache-control"], "no-store")

    got = client.get("/no-such-page")
    check("the app's own requests still get JSON", (got.status_code, got.json()), (404, {"error": "not found"}))
    got = client.get("/ui/assets/missing.js", headers=BROWSER)
    check("a missing file stays a plain 404", got.headers["content-type"], "application/json")

    def broken(request):
        raise RuntimeError("database locked: secret detail")

    monkeypatch.setattr(web, "_user", broken)
    got = client.get("/admin", headers=BROWSER)
    check("a failure is a 500", got.status_code, 500)
    check("shown as a page", "<h1>Something went wrong</h1>" in got.text, True)
    check("without the detail of what failed", "secret detail" in got.text, False)
    got = client.get("/admin")
    check("to the app, as JSON", (got.status_code, got.json()), (500, {"error": "server error"}))


def test_forbidden_page(check):
    page = web._forbidden({"name": "Nurse <Ayesha>", "role_titles": ["Viewer"]})
    check("a page needing another role says who is signed in", "Nurse &lt;Ayesha&gt; (Viewer)" in page, True)
    check("in the same plain page", "You do not have access to this page" in page, True)
