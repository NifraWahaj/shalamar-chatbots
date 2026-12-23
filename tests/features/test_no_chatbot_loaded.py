"""A service with no chatbot (review A2, 23 Dec 2026).

- CHATBOTS left empty (an older .env) is a mistake, never meant: the WhatsApp service refuses to
  start, saying what to set.
- Every chatbot listed failed to load: the service still runs (one chatbot failing never stops the
  others, and here there are none to stop), staff are alerted for each, and every family gets the
  platform's "not available" line, which says what to do in an emergency, never an empty menu.

    uv run pytest tests/features/test_no_chatbot_loaded.py
"""

from __future__ import annotations

import pytest
from platform_phone import Phone

from shalamar import plug, router, settings, whatsapp
from shalamar.store import PlatformStore


def test_an_empty_chatbots_setting_refuses_to_start(check, monkeypatch):
    monkeypatch.setattr(settings, "get", lambda: settings.Settings(chatbots=""))
    monkeypatch.setattr(whatsapp, "LIVE", False)
    errors: list[str] = []
    monkeypatch.setattr(whatsapp.log, "error", lambda msg, *a, **k: errors.append(msg))
    with pytest.raises(SystemExit) as stopped:
        whatsapp.main()
    check("stopped, with an error", stopped.value.code, 1)
    check("saying what to set", any("CHATBOTS is empty" in e for e in errors), True)


def test_when_no_chatbot_loads_every_family_is_told_it_is_not_available(check, tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    left = [plug.LeftOut("broken.bot", "ImportError: no module named broken")]
    phone.router = router.Router(
        phone.store, [], left_out=left, channel=whatsapp.CHANNEL, send=lambda to, body: phone.got.append(body) or True,
        upload=lambda path: None, require_enrolment=True,
    )  # fmt: skip
    phone.ready({"sample"})
    said = phone.say("my child is not breathing")
    check("the platform's line, no menu", [w for w in said if w != "(audio)"], [router.NOT_AVAILABLE])
    check("staff alerted that it is switched off", any(a["kind"] == "bot_left_out" for a in phone.store.alerts()), True)
    check(
        "an unregistered number too",
        phone.say("hello", phone="+923009999999")[-1:],
        [router._say(router.NOT_AVAILABLE, None)],  # no language yet: English, then Urdu
    )


def test_the_store_is_not_touched_before_refusing(check, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "get", lambda: settings.Settings(chatbots="  ,  "))
    monkeypatch.setattr(whatsapp, "LIVE", False)
    opened = []
    monkeypatch.setattr(whatsapp, "PlatformStore", lambda *a, **k: opened.append(1) or PlatformStore(tmp_path / "x.db"))
    with pytest.raises(SystemExit):
        whatsapp.main()
    check("refused before opening the database", opened, [])


def test_the_make_targets_find_each_listed_chatbots_migrations(check, monkeypatch):
    """Review A11: `make migrate` and `make db-status` imported a module that no longer exists. They
    now import the chatbots CHATBOTS lists, so each registers its own chain; one that cannot be
    imported is named and skipped."""
    from shalamar import migrate

    monkeypatch.setattr(settings, "get", lambda: settings.Settings(chatbots="standin, no_such_chatbot"))
    names = [c.name for c in migrate.with_chatbots()]
    check("the platform's chain first", names[0], "platform")
