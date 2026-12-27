"""Urdu for a number whose chatbots have no `buttons`, `signs` or `modules` section in their Urdu
file: the English label is kept, and nothing fails (review K1, 23 Dec 2026).

    uv run pytest tests/features/test_urdu_sections.py
"""

from __future__ import annotations

import pytest

from shalamar import translation


@pytest.fixture(autouse=True)
def only_messages(monkeypatch):
    monkeypatch.setattr(translation, "_words", lambda language: {"messages": {}})


def test_a_button(check):
    check("kept as it is", translation.button({"id": "yes", "label": "Yes"}, "ur"), {"id": "yes", "label": "Yes"})


def test_a_modules_opening(check):
    check("in English", translation.intro("fever", "About the fever.", "ur"), "About the fever.")
