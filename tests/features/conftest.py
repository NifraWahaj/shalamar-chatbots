"""Shared set-up for the platform's feature tests (tests/features/); each chatbot's are with it
(the paediatric chatbot's: bots/paediatrics/tests/features/).

Each test plays part of the system through, against its own throwaway database, and names
each thing it checks: `check(label, got, want)` reports every label as its own subtest, so
a failure says exactly what broke while the rest of the scenario still runs.
"""

import pytest


@pytest.fixture
def check(subtests):
    """`check(label, got, want)`: one named check, reported on its own."""

    def check(label: str, got, want) -> bool:
        with subtests.test(msg=label):
            assert got == want, f"{label}: got {got!r}, want {want!r}"
        return got == want

    return check


@pytest.fixture
def phone(tmp_path, monkeypatch):
    """A family's WhatsApp on the shared number, with the two stand-in chatbots (platform_phone.py)."""
    from platform_phone import Phone

    return Phone(tmp_path, monkeypatch)
