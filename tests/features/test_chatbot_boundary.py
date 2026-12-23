"""A chatbot reaches the platform's records only through the platform's own functions: no chatbot
in bots/ reads or writes one of the platform's tables itself (its SQL names only its own tables).
So the platform can change how it keeps its records without breaking a chatbot.

    uv run pytest tests/features/test_chatbot_boundary.py
"""

from __future__ import annotations

import ast
import contextlib
import re
import sqlite3
from pathlib import Path

from shalamar import migrate

ROOT = Path(__file__).resolve().parents[2]
SQL = r"\b(?:FROM|JOIN|INTO|UPDATE)\s+({})\b"


def _platform_tables(tmp_path: Path) -> set[str]:
    path = tmp_path / "p.db"
    migrate.upgrade(path)
    with contextlib.closing(sqlite3.connect(path)) as db:
        return {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            if not r[0].startswith(("sqlite_", "alembic_version"))
        }


def _sql_on(tables: set[str], source: Path, root: Path = ROOT) -> list[str]:
    """Each string in this file that names one of these tables in SQL, as file:line and table."""
    pattern = re.compile(SQL.format("|".join(sorted(tables))), re.IGNORECASE)
    found = []
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found += [f"{source.relative_to(root)}:{node.lineno} {m[1]}" for m in pattern.finditer(node.value)]
    return found


def test_no_chatbot_touches_a_platform_table(check, tmp_path):
    tables = _platform_tables(tmp_path)
    check("the platform's tables are found", {"message", "audit", "household", "hold"} <= tables, True)
    sources = [p for p in sorted(ROOT.glob("bots/*/src/**/*.py")) if "migrations" not in p.parts]
    check("the chatbots' code is found", len(sources) > 10, True)
    check("no chatbot's SQL names a platform table", [f for p in sources for f in _sql_on(tables, p)], [])


def test_the_check_finds_one(check, tmp_path):
    """The check itself: SQL on a platform table is caught, on the chatbot's own is not."""
    sample = tmp_path / "sample.py"
    sample.write_text('Q = "SELECT channel FROM message WHERE case_ref=?"\nR = "SELECT id FROM child"\n')
    check("caught", [f.split(" ")[1] for f in _sql_on({"message", "household"}, sample, tmp_path)], ["message"])
