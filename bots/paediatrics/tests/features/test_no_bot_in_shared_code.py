"""The shared code names no chatbot that is not plugged in: nothing of the diabetes chatbot is left
after it was taken out (22 Dec 2026), so its authors can plug it in through the shared interface.

    uv run pytest tests/features/test_no_bot_in_shared_code.py

Migrations are left out: they are the history of the database, and 0002-0004 describe what was
there. The paediatric chatbot is still part of the shared code until it is moved to a plug-in of
its own (handoff plan, steps 2-6), so this checks the bot that was removed.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # the project folder
SHARED = ["src", "frontend/src", "frontend/e2e", "frontend/index.html", "config", "knowledge", "languages", "tools", "docs",
          "Dockerfile", ".dockerignore", "compose.yaml", "compose.proxy.yaml", ".github", "pyproject.toml",
          "README.md", "Makefile", ".pre-commit-config.yaml", "media"]  # fmt: skip
NAMES = re.compile(r"diabet|triage_bot|diabetes_bot|diacare|ذیابیطس", re.IGNORECASE)
TEXT = {".py", ".ts", ".tsx", ".json", ".yaml", ".yml", ".md", ".html", ".toml", ".css", ".sh", ".txt", ""}


def _files():
    for name in SHARED:
        top = ROOT / name
        found = [top] if top.is_file() else sorted(p for p in top.rglob("*") if p.is_file())
        for path in found:
            if path.suffix in TEXT and "node_modules" not in path.parts:
                yield path


def test_no_shared_file_names_the_removed_bot(check):
    named = []
    for path in _files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        named += [f"{path.relative_to(ROOT)}:{n}" for n, line in enumerate(text.splitlines(), 1) if NAMES.search(line)]
    check("no file names it", named, [])


def test_there_are_files_to_check(check):
    check("the shared code is found", sum(1 for _ in _files()) > 100, True)


def test_the_platform_keeps_no_chatbots_wording(check):
    """The menu lines, buttons and register lines are each chatbot's own description
    (src/shalamar/plug.py), not the platform's."""
    from shalamar_paediatrics.description import DESCRIPTION

    platform = ["src/shalamar/router.py", "src/shalamar/plug.py", "src/shalamar/programmes.py",
                "src/shalamar/whatsapp.py", "src/shalamar/api_v2.py", "src/shalamar/api_models.py",
                "src/shalamar/accounts.py", "frontend/src/features/staff", "frontend/src/features/registry",
                "frontend/src/features/cases"]  # fmt: skip
    # Its lines (its single pick words, such as "child", are ordinary words in any code).
    words = [DESCRIPTION.name, DESCRIPTION.menu_line, DESCRIPTION.button, DESCRIPTION.register_line]
    found = []
    for name in platform:
        top = ROOT / name
        for path in [top] if top.is_file() else sorted(top.rglob("*")):
            if path.is_file() and path.suffix in {".py", ".ts", ".tsx"} and ".test." not in path.name:
                text = path.read_text(encoding="utf-8")
                found += [f"{path.relative_to(ROOT)}: {w!r}" for w in words if w in text]
    check("none of it in the platform's files", found, [])
