"""Whole conversations, in English and Urdu, go exactly as they are recorded: every message, button,
picture and voice note, and what is kept afterwards (tools/record_conversations.py).

    uv run pytest bots/paediatrics/tests/test_recorded_conversations.py
"""

import pytest

import record_conversations as recorded


@pytest.mark.parametrize("language", recorded.LANGUAGES)
@pytest.mark.parametrize("name", recorded.CONVERSATIONS)
def test_goes_as_recorded(name, language):
    changed = recorded.difference(name, language)
    assert not changed, "\n".join(["If this change is intended, save it: record_conversations.py --update", *changed])


def test_no_recording_is_left_over():
    kept = {recorded.saved(n, language).name for n in recorded.CONVERSATIONS for language in recorded.LANGUAGES}
    assert {p.name for p in recorded.FOLDER.glob("*.txt")} == kept
