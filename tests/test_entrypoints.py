"""Every program that reads settings loads .env before anything else.

`envfile` puts .env into the environment; modules read their settings (the database path,
WhatsApp tokens) when they are imported, so a program that imported anything of ours before
`envfile` would run with the wrong settings. An import sorter would happily do that, and no
other test would notice: the suite never reads .env.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = sorted(
    p
    for p in [*ROOT.glob("src/shalamar/*.py"), *ROOT.glob("tools/*.py")]
    if "import envfile" in p.read_text(encoding="utf-8")
)


def first_import_of_ours(path: Path) -> str | None:
    """The first of the package's modules the program imports, as `shalamar.<module>`."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "shalamar":
            if node.module == "shalamar":
                return f"shalamar.{node.names[0].name}"
            return node.module
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] == "shalamar":
                    return a.name
    return None


def test_there_are_programs_to_check():
    assert {p.name for p in PROGRAMS} >= {"web.py", "whatsapp.py", "staff.py", "maintenance.py"}


@pytest.mark.parametrize("program", PROGRAMS, ids=[p.name for p in PROGRAMS])
def test_env_is_loaded_first(program):
    assert first_import_of_ours(program) == "shalamar.envfile"
