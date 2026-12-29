"""The shared emergency words (languages/<code>/emergencies.yaml) as the platform reads them for every chatbot:
an ordinary phrase that holds them is set aside (languages/danger.yaml, src/shalamar/danger.py).

    uv run pytest tests/features/test_danger.py
"""

import pytest

from shalamar import emergencies


@pytest.mark.parametrize(
    "said",
    [
        "he is not breathing fast",
        "he does not have breathing problems",
        "no breathing problems",
        "breathing problems are gone now",
    ],
)
def test_an_ordinary_answer_is_no_emergency(said):
    assert not emergencies.found(said)


@pytest.mark.parametrize("said", ["he is not breathing", "he has breathing problems", "saans nahi le raha"])
def test_the_emergency_is_still_found(said):
    assert emergencies.found(said)
