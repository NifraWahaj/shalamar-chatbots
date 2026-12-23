"""/health answers 503 when families could not be served: no chatbot started, a full disk, or the
database gone (review L2, 23 Dec 2026). It says no more than that, being on the internet.

    uv run pytest tests/features/test_health_says_when_not_working.py
"""

from __future__ import annotations

import shutil
from collections import namedtuple
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from platform_phone import Phone

from shalamar import whatsapp

Disk = namedtuple("Disk", "total used free")


@pytest.fixture
def service(tmp_path, monkeypatch):
    phone = Phone(tmp_path, monkeypatch)
    return phone, TestClient(whatsapp.create_app(phone.router))


def test_working(check, service):
    r = service[1].get("/health")
    check("ok", (r.status_code, r.json()["status"]), (200, "ok"))


@pytest.mark.parametrize("wrong", ["no chatbot", "a full disk", "no database"])
def test_not_working(check, service, monkeypatch, wrong):
    phone, client = service
    if wrong == "no chatbot":
        phone.router.bots.clear()
    elif wrong == "a full disk":
        monkeypatch.setattr(shutil, "disk_usage", lambda path: Disk(500, 500, 1024))
    else:
        Path(phone.store.path).unlink()
    r = client.get("/health")
    check(wrong, (r.status_code, r.json()), (503, {"status": "fail", "service": "whatsapp"}))
