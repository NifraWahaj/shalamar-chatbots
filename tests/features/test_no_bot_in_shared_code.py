"""The shared code names no other chatbot: the platform knows a chatbot only by what it declares
(src/shalamar/plug.py), so one can be added, changed or taken out without touching it.

    uv run pytest tests/features/test_no_bot_in_shared_code.py

Checked for every folder in bots/ but the paediatric chatbot's, and for the diabetes chatbot, taken
out on 22 Dec 2026 until its authors plug it in. The files that list the chatbots to install, build
and test (LISTS) may name one, but only as a package, module, folder or list entry. The guides
(docs/, README.md) and each chatbot's own staff pages (frontend/src/bots/) may name one freely.

Migrations are left out: they are the history of the database, and 0002-0004 describe what was
there. The paediatric chatbot is still named in the shared code.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the project folder
SHARED = ["src", "frontend/src", "frontend/e2e", "frontend/index.html", "config", "knowledge", "languages", "tools",
          ".dockerignore", "compose.yaml", "compose.proxy.yaml", ".pre-commit-config.yaml", "media"]  # fmt: skip
LISTS = ["pyproject.toml", "Dockerfile", "Makefile", ".github"]
OWN_PAGES = ROOT / "frontend/src/bots"
TEXT = {".py", ".ts", ".tsx", ".json", ".yaml", ".yml", ".md", ".html", ".toml", ".css", ".sh", ".txt", ""}
TAKEN_OUT = ["diabet", "triage_bot", "diacare", "ذیابیطس"]


def _others() -> list[str]:
    """The other chatbots' folders, which are named after their programmes."""
    return sorted(p.parent.name for p in (ROOT / "bots").glob("*/pyproject.toml") if p.parent.name != "paediatrics")


def _files(tops: list[str]):
    for name in tops:
        top = ROOT / name
        found = [top] if top.is_file() else sorted(p for p in top.rglob("*") if p.is_file())
        for path in found:
            if path.suffix in TEXT and "node_modules" not in path.parts and not path.is_relative_to(OWN_PAGES):
                yield path


def _without_entries(text: str, bots: list[str]) -> str:
    """The text without the ways a list names a chatbot: shalamar-x, shalamar_x.bot, bots/x, name: x."""
    for bot in bots:
        b = re.escape(bot)
        text = re.sub(rf"shalamar-{b}\b|shalamar_{b}\b|bots/{b}\b|(?<=name: ){b}(?=\s*$)", "", text, flags=re.MULTILINE)
    return text


def _naming(text: str, names: list[str]) -> list[int]:
    """The lines with one of these names in them."""
    pattern = re.compile("|".join(map(re.escape, names)), re.IGNORECASE)
    return [n for n, line in enumerate(text.splitlines(), 1) if pattern.search(line)]


def _named(tops: list[str], bots: list[str], names: list[str]) -> list[str]:
    found = []
    for path in _files(tops):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found += [f"{path.relative_to(ROOT)}:{n}" for n in _naming(_without_entries(text, bots), names)]
    return found


def test_no_shared_file_names_another_chatbot(check):
    names = [*_others(), *TAKEN_OUT]
    check("no shared file names one", _named(SHARED, [], names), [])
    check("the lists name one only as an entry", _named(LISTS, _others(), names), [])


def test_an_entry_in_a_list_is_told_from_a_special_case(check):
    entries = (
        'chatbots = ["shalamar-paediatrics", "shalamar-example"]\n'
        "CHATBOTS=shalamar_paediatrics.bot,shalamar_example.bot\n"
        "          - name: example\n"
        "            run: uv run pytest bots/example/tests\n"
    )
    check("entries are allowed", _naming(_without_entries(entries, ["example"]), ["example"]), [])
    special = "RUN if example; then pip install extra; fi\nEXAMPLE_KEY=1\n"
    check("anything else is caught", _naming(_without_entries(special, ["example"]), ["example"]), [1, 2])


def test_there_are_files_to_check(check):
    check("the shared code is found", sum(1 for _ in _files([*SHARED, *LISTS])) > 100, True)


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
