"""Shared set-up for the paediatric chatbot's tests (pytest): the chatbot played through the platform,
with it listed as the app lists it.

    uv run pytest bots/paediatrics/tests                       everything below
    uv run pytest bots/paediatrics/tests/test_rules.py         one layer

Layers, in the summary printed at the end:
    Clinical cases   tests/test_clinical_cases.py   sick children played through the chatbot
    Rule cases       tests/test_rules.py            every rule at its booklet cut-offs
    Rulebook checks  tests/test_rulebook.py         the rulebook is complete and consistent
    Family messages  tests/test_family_messages.py  what families read stays safe and within limits
    Safety           tests/test_safety.py           behaviours that must never break
    Features         tests/features/                each feature played through (counted by its checks)
    Snapshot         tests/test_snapshot.py         no rule outcome changed by accident
    Conversations    tests/test_recorded_conversations.py  whole conversations go as recorded
"""

import os
import tempfile
from collections import defaultdict
from pathlib import Path

import pytest

# Before anything opens the store: a database of the suite's own, never data/triage.db.
os.environ.setdefault("TRIAGE_DB", str(Path(tempfile.mkdtemp()) / "suite.db"))
# The app's chatbots (as the Dockerfile lists them): the platform names none.
os.environ.setdefault("CHATBOTS", "shalamar_paediatrics.bot")

from shalamar_paediatrics.store import SQLiteStore


@pytest.fixture(autouse=True)
def close_stores(monkeypatch):
    """Every store a test opens is closed when the test ends, so no connection outlives it."""
    opened: list[SQLiteStore] = []
    init = SQLiteStore.__init__

    def recording_init(self, *args, **kwargs):
        init(self, *args, **kwargs)
        opened.append(self)

    monkeypatch.setattr(SQLiteStore, "__init__", recording_init)
    yield
    for store in opened:
        store.close()


@pytest.fixture(autouse=True)
def agreed_permissions():
    """Each test starts with the agreed file, not a store a previous test's server bound."""
    from shalamar import permissions

    yield
    permissions.unbind()
    permissions.agreed.cache_clear()


LAYERS = {
    "test_clinical_cases.py": "Clinical cases",
    "test_rules.py": "Rule cases",
    "test_rulebook.py": "Rulebook checks",
    "test_family_messages.py": "Family messages",
    "test_safety.py": "Safety",
    "features": "Features",
    "test_snapshot.py": "Snapshot",
    "test_recorded_conversations.py": "Conversations",
}


def _layer(nodeid: str) -> str | None:
    path = Path(nodeid.split("::")[0])
    return LAYERS.get("features" if "features" in path.parts else path.name)


def pytest_terminal_summary(terminalreporter):
    """Passed out of run, per layer. A feature test names each thing it checks (a subtest), so
    the features are counted by those checks; the other layers by their tests."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for key, reports in terminalreporter.stats.items():
        outcome = key.removeprefix("subtests ")
        if outcome not in ("passed", "failed", "error"):
            continue
        for rep in reports:
            if getattr(rep, "when", "call") != "call" and outcome == "passed":
                continue
            layer = _layer(rep.nodeid)
            is_check = key.startswith("subtests ")
            # A feature test that names its checks is counted by them, not again as a whole.
            if layer is None or (layer == "Features" and not is_check and _named_checks(terminalreporter, rep.nodeid)):
                continue
            counts[layer][1] += 1
            counts[layer][0] += outcome == "passed"
    if counts:
        terminalreporter.write_sep("=", "Summary by layer")
        for layer in LAYERS.values():
            if layer in counts:
                ok, total = counts[layer]
                terminalreporter.write_line(
                    f"  {layer:<16} {ok}/{total}" + ("" if ok == total else "   <- see failures above")
                )


def _named_checks(terminalreporter, nodeid: str) -> bool:
    return any(r.nodeid == nodeid for k, v in terminalreporter.stats.items() if k.startswith("subtests ") for r in v)
