"""Which of the chatbot's folders may use which (the contracts in its pyproject.toml,
[tool.importlinter], checked by import-linter), that only store/ queries the database, and that no file grows
too long to read at one sitting.

uv run pytest bots/paediatrics/tests/test_folders.py
"""

import ast
from pathlib import Path

from importlinter.cli import lint_imports

HOME = Path(__file__).resolve().parents[1]
PYPROJECT = HOME / "pyproject.toml"
PACKAGE = HOME / "src" / "shalamar_paediatrics"
LONGEST = 400  # lines


def queries(source: str) -> list[int]:
    """The lines that use a database connection: `.db`, or `.execute(...)` on anything."""
    return [
        n.lineno
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Attribute) and n.attr in ("db", "execute", "executemany", "executescript")
    ]


def test_each_folder_uses_only_what_it_may(capsys):
    broken = lint_imports(config_filename=str(PYPROJECT), no_cache=True)
    assert broken == 0, capsys.readouterr().out


def test_only_the_store_queries_the_database():
    found = {
        str(p.relative_to(PACKAGE)): lines
        for p in PACKAGE.rglob("*.py")
        if "store" not in p.relative_to(PACKAGE).parts and (lines := queries(p.read_text(encoding="utf-8")))
    }
    assert found == {}


def test_a_query_is_found():
    assert queries("x = 1\nrow = store.db.execute('SELECT 1')\n") == [2, 2]


def test_no_file_is_too_long():
    lines = {str(p.relative_to(PACKAGE)): p.read_text(encoding="utf-8").count("\n") for p in PACKAGE.rglob("*.py")}
    assert {name: n for name, n in lines.items() if n > LONGEST} == {}
