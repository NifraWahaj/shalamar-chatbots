"""Every chatbot in the repository (a package of its own in bots/) has its tests in CI: an entry of its
own in the `bot` matrix of .github/workflows/check.yml and weekly-update.yml.

    uv run pytest bots/paediatrics/tests/features/test_ci_bots.py
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]  # the project folder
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
    """The repository's chatbots: each folder in bots/ with a package of its own."""
    return sorted(p.parent.name for p in (ROOT / "bots").glob("*/pyproject.toml"))


def test_every_plugged_in_chatbot_has_its_tests_in_ci(check):
    for workflow in WORKFLOWS:
        check(f"{workflow}: an entry for each chatbot", missing(_plugged(), workflow), [])


def test_a_chatbot_with_no_entry_is_caught(check):
    check("one with no matrix entry", missing(["paediatrics", "no_such_bot"], "check.yml"), ["no_such_bot"])
