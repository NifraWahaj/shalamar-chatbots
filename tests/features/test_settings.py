"""Settings (src/shalamar/settings.py) and the services' logs (src/shalamar/logs.py).

    uv run pytest tests/features/test_settings.py

Every setting is read in one place, typed and checked; a bad value stops the program with the
setting's name; secrets are never shown; .env.example lists exactly the settings there are.
Logs are one line per event, as JSON for the services, and never hold a whole phone number.
"""

import json
import logging
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from shalamar import logs
from shalamar.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
# Read by the run scripts (deploy/run_*.sh), Docker Compose or Caddy, not by the app.
NOT_THE_APP = {
    "PYTHON",
    "HOST_WEB_PORT",
    "HOST_BOT_PORT",
    "PAGES_MODE",
    "BOT_DOMAIN",
    "STAFF_DOMAIN",
    "STAFF_ALLOWED_IPS",
    "ACME_EMAIL",
}


@pytest.fixture
def clean_env(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    return monkeypatch


def test_settings_are_typed_and_checked(check, clean_env):
    s = Settings()
    check("with nothing set, the defaults", (s.web_port, s.require_enrolment, s.log_format), (8000, True, "text"))
    check("the database is in data/ by default", s.triage_db, ROOT / "data" / "triage.db")

    clean_env.setenv("WEB_PORT", "9000")
    clean_env.setenv("COOKIE_SECURE", "1")
    clean_env.setenv("REQUIRE_ENROLMENT", "0")
    clean_env.setenv("WHATSAPP_VERBOSE", "yes")
    s = Settings()
    check(
        "values are read as their types, as the old code read them",
        (s.web_port, s.cookie_secure, s.require_enrolment, s.whatsapp_verbose),
        (9000, True, False, True),
    )

    for name, bad in (("WEB_PORT", "eight thousand"), ("LOG_LEVEL", "LOUD")):
        clean_env.setenv(name, bad)
        with pytest.raises(ValidationError) as caught:
            Settings()
        check(f"a bad {name} is refused, by name", name.lower() in str(caught.value), True)
        clean_env.delenv(name)


def test_secrets_are_never_shown(check, clean_env, monkeypatch):
    from shalamar import settings

    clean_env.setenv("WHATSAPP_TOKEN", "EAAG-real-token")
    clean_env.setenv("WHATSAPP_APP_SECRET", "app-secret")
    monkeypatch.setattr(settings, "get", lambda: Settings())
    shown = settings.shown()
    check("the token is only said to be set", shown["WHATSAPP_TOKEN"], "set (hidden)")
    check("no secret's value appears", any("real-token" in v or "app-secret" in v for v in shown.values()), False)
    check("nor in the settings' own text", "real-token" in repr(Settings()), False)


def test_env_example_lists_every_setting(check):
    listed = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", (ROOT / ".env.example").read_text(encoding="utf-8"), re.M))
    names = {n.upper() for n in Settings.model_fields}
    check("every setting is in .env.example", sorted(names - listed), [])
    check("and nothing there that is not a setting", sorted(listed - names - NOT_THE_APP), [])


def test_settings_are_only_read_in_one_place(check):
    readers = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "src" / "shalamar").rglob("*.py")
        if "os.environ" in p.read_text(encoding="utf-8") and p.name not in ("envfile.py", "settings.py")
    ]
    check("no module reads the environment itself", readers, [])


def _record(msg, **extra):
    record = logging.LogRecord("shalamar.whatsapp", logging.INFO, __file__, 1, msg, None, None)
    record.__dict__.update(extra)
    return record


def test_logs(check):
    line = logs.JsonFormatter("whatsapp").format(_record("message received", family=logs.masked("923001234567")))
    out = json.loads(line)
    check("a JSON log is one object on one line", "\n" in line, False)
    check(
        "with when, how bad, which service, and the fields given",
        (out["level"], out["service"], out["message"], out["family"]),
        ("INFO", "whatsapp", "message received", "...4567"),
    )
    check("a phone number shows only its last four digits", logs.masked("+92 300 1234567"), "...4567")
    text = logs.TextFormatter("web").format(_record("staff pages starting", url="http://localhost:8000"))
    check(
        "a text log reads as a sentence, then the fields",
        text.endswith("staff pages starting  url=http://localhost:8000"),
        True,
    )
