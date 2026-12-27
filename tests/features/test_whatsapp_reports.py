"""Meta's delivery reports are logged, and the service does not start with half its WhatsApp settings.

uv run pytest tests/features/test_whatsapp_reports.py
"""

from __future__ import annotations

import json
import logging

import pytest

from shalamar import whatsapp


def _report(status: str) -> bytes:
    one = {"id": "wamid.1", "status": status, "recipient_id": "923001234567"}
    return json.dumps({"entry": [{"changes": [{"value": {"statuses": [one]}}]}]}).encode()


def test_a_delivery_is_logged(check, caplog):
    caplog.set_level(logging.INFO, logger="shalamar.whatsapp")
    for status in ("sent", "read"):
        whatsapp.process(None, _report(status))
    check("sent and read are not", [r.message for r in caplog.records], [])
    whatsapp.process(None, _report("delivered"))
    check("delivered is, once", [r.message for r in caplog.records], ["a message was delivered"])
    check("with the number masked", caplog.records[0].family, "...4567")


@pytest.mark.parametrize(
    ("token", "number", "missing"),
    [("t", "", "WHATSAPP_PHONE_NUMBER_ID"), ("", "555", "WHATSAPP_TOKEN")],
)
def test_half_the_settings_stop_it(check, monkeypatch, caplog, token, number, missing):
    monkeypatch.setattr(whatsapp, "TOKEN", token)
    monkeypatch.setattr(whatsapp, "PHONE_NUMBER_ID", number)
    monkeypatch.setattr(whatsapp.logs, "setup", lambda _service: None)
    monkeypatch.setattr(whatsapp, "PlatformStore", lambda: pytest.fail("it went on to open the database"))
    with pytest.raises(SystemExit):
        whatsapp.main()
    check("it names what is missing", f"{missing} is not set" in caplog.text, True)
