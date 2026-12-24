"""
A throwaway copy of the staff server, for end-to-end tests
(frontend/e2e, Playwright) and for trying the pages by hand: their own empty database, the
test families and one test account per kind of user. Nothing
it does reaches the real database, WhatsApp or the live service.

    python3 tools/e2e_server.py               staff http://127.0.0.1:8765
    E2E_PORT=8766 python3 tools/e2e_server.py

Serves the React pages from frontend/dist, so build them first (npm run build in frontend/).
The accounts below are test fixtures, valid only on this throwaway database.
"""

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("E2E_PORT", "8765"))
os.environ["TRIAGE_DB"] = str(Path(tempfile.mkdtemp(prefix="shalamar-e2e-")) / "e2e.db")  # before the store opens
os.environ.setdefault("FRONTEND_DIST", str(ROOT / "frontend" / "dist"))
os.environ.setdefault("CHATBOTS", "shalamar_paediatrics.bot")  # the app's chatbots

import uvicorn

from shalamar import accounts, plug, programmes, settings, web
from shalamar.store import PlatformStore
from test_families import ensure as add_test_families

# Every fixture account's password; Playwright passes its own (frontend/e2e/accounts.ts).
PASSWORD = os.environ.get("E2E_PASSWORD", "e2e test password")
ACCOUNTS = [
    # username, name, roles, job title
    ("admin", "Ayesha Admin", ["doctor", "registration_officer", "programme_lead", "system_admin"], "consultant"),
    ("lead", "Lubna Lead", ["programme_lead"], "hod"),
    ("doctor", "Dr Saad Consultant", ["doctor"], "consultant"),
    ("viewer", "Vania Viewer", ["viewer"], "ms"),
    ("frontdesk", "Fatima Front Desk", ["registration_officer"], "registration_officer"),
]
# A conversation under way for each of the test families (frontend/e2e/cases.spec.ts, and
# Zainab's for frontend/e2e/accessibility.spec.ts): the child picked, then the problem, so each
# test has its own case.
CASE_FAMILIES = ["923000000101", "923000000111", "923000000121", "923000000131", "923000000141", "923000000151"]


def start_cases(conv) -> None:
    for phone in CASE_FAMILIES:
        conv.greeting("web", phone)
        conv.handle("web", phone, "1")
        conv.handle("web", phone, "he has a cough")


def seed(store) -> None:
    terminal = {"id": "", "username": "e2e", "name": "e2e"}
    for username, name, chosen, job_title in ACCOUNTS:
        out = accounts.create(
            store, terminal, username, name, chosen, PASSWORD, job_title=job_title, works_in=list(programmes.known())
        )
        if not out.get("ok"):
            raise SystemExit(f"Could not create the account: {out}")


if __name__ == "__main__":
    store = PlatformStore()
    chatbots, _ = plug.load(plug.listed(settings.get().chatbots), Path(store.path).parent, platform=store)
    conv = next(one.bot.conv for one in chatbots if one.description.programme == "paediatrics")
    add_test_families(conv.store)
    seed(store)
    start_cases(conv)
    app = web.create_app(store, chatbots=chatbots, frontend_dist=Path(os.environ["FRONTEND_DIST"]))
    print(
        f"e2e server: staff http://127.0.0.1:{PORT} (database {os.environ['TRIAGE_DB']})",
        flush=True,
    )
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
