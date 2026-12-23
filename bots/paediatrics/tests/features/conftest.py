"""Shared set-up for the feature tests (tests/features/).

Each test plays part of the system through, against its own throwaway database, and names
each thing it checks: `check(label, got, want)` reports every label as its own subtest, so
a failure says exactly what broke while the rest of the scenario still runs.
"""

import socket
import threading
import time

import pytest
import uvicorn
from helpers import app_conversation, staff_server

import test_families


@pytest.fixture
def check(subtests):
    """`check(label, got, want)`: one named check, reported on its own."""

    def check(label: str, got, want) -> bool:
        with subtests.test(msg=label):
            assert got == want, f"{label}: got {got!r}, want {want!r}"
        return got == want

    return check


# ---- the staff pages' server ------------------------------------------------------------------


@pytest.fixture
def frontend_dist(tmp_path):
    """A stand-in for the React build (frontend/dist): one page and one asset, and a file just
    outside it that must never be served. These tests are about who may open what."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("not for the web")
    return dist


@pytest.fixture
def staff_conv(tmp_path):
    """The chatbot on a throwaway database, as the server makes it, with the test families."""
    conv = app_conversation(tmp_path / "staff.db")
    test_families.ensure(conv.store)
    return conv


@pytest.fixture
def staff_app(staff_conv, frontend_dist):
    return staff_server(staff_conv, frontend_dist=frontend_dist)


@pytest.fixture
def live_server(staff_app):
    """The staff pages' server really listening, on a spare port: its address."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(staff_app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)
