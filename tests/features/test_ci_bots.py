"""Every chatbot plugged in by the repository's own settings has its tests in CI: an entry of its own
in the `bot` matrix of .github/workflows/check.yml and weekly-update.yml.

    uv run pytest tests/features/test_ci_bots.py

Only the repository's default CHATBOTS is known here: a chatbot listed only in a server's .env is
not (src/shalamar/settings.py).
"""

from pathlib import Path

import yaml

from shalamar import paediatric_description, plug
from shalamar.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ["check.yml", "weekly-update.yml"]


def _matrix(workflow: str) -> list[str]:
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))["jobs"]
    return [
        entry["name"] for job in jobs.values() for entry in job.get("strategy", {}).get("matrix", {}).get("bot", [])
    ]


def missing(programmes: list[str], workflow: str) -> list[str]:
    have = set(_matrix(workflow))
    return [p for p in programmes if p not in have]


def _plugged() -> list[str]:
    default = Settings.model_fields["chatbots"].default
    found, left = plug.descriptions(plug.listed(default), taken={paediatric_description.PROGRAMME})
    assert not left, f"the repository's CHATBOTS names chatbots that cannot be read: {left}"
    return [paediatric_description.PROGRAMME, *(d.programme for d in found)]


def test_every_plugged_in_chatbot_has_its_tests_in_ci(check):
    for workflow in WORKFLOWS:
        check(f"{workflow}: an entry for each chatbot", missing(_plugged(), workflow), [])


def test_a_chatbot_with_no_entry_is_caught(check):
    check("one with no matrix entry", missing(["paediatrics", "no_such_bot"], "check.yml"), ["no_such_bot"])
