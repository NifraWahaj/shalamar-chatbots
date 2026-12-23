"""The platform depends on no chatbot (platform step 6g): nothing in src/shalamar imports a chatbot's
package (bots/<programme>/src), no chatbot imports another's, and in the staff pages nothing shared
imports a chatbot's own folder (frontend/src/bots/<programme>) but the two lists of them
(bots/cases.ts, bots/registry.ts). The app lists its chatbots (CHATBOTS); the platform names none.

    uv run pytest tests/features/test_platform_imports.py
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLATFORM = ROOT / "src" / "shalamar"
BOTS = ROOT / "bots"
PAGES = ROOT / "frontend" / "src"
# What may import a chatbot's own staff-page folder: the lists of the app's chatbots.
PAGE_LISTS = {PAGES / "bots" / "cases.ts", PAGES / "bots" / "routes.ts"}
_TS_IMPORT = re.compile(r"""(?:from|import)\s*\(?\s*['"](@/bots/[^'"]+|\.\.?/[^'"]*bots/[^'"]+)['"]""")


def chatbot_packages() -> dict[str, Path]:
    """Each chatbot's Python package, by name: bots/<programme>/src/<package>."""
    return {p.name: p for p in BOTS.glob("*/src/*") if (p / "__init__.py").is_file()}


def imported(path: Path) -> set[str]:
    """The top-level packages a Python file imports, at the top or inside a function."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module.split(".")[0])
    return out


def platform_imports_of_chatbots(platform: Path, packages: set[str]) -> list[str]:
    return [
        f"{p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}: {name}"
        for p in sorted(platform.rglob("*.py"))
        for name in sorted(imported(p) & packages)
    ]


def test_there_are_chatbots_and_a_platform_to_check(check):
    check("the paediatric chatbot's package is found", "shalamar_paediatrics" in chatbot_packages(), True)
    check("and the platform's files", sum(1 for _ in PLATFORM.rglob("*.py")) > 50, True)


def test_the_platform_imports_no_chatbot(check):
    check("no platform file imports a chatbot", platform_imports_of_chatbots(PLATFORM, set(chatbot_packages())), [])


def test_no_chatbot_imports_another(check):
    packages = chatbot_packages()
    found = []
    for name, folder in packages.items():
        others = set(packages) - {name}
        found += [f"{name}: {f.relative_to(ROOT)} imports {', '.join(sorted(imported(f) & others))}"
                  for f in sorted(folder.rglob("*.py")) if imported(f) & others]  # fmt: skip
    check("each imports only the platform and itself", found, [])


def test_the_shared_staff_pages_import_no_chatbots_folder(check):
    found = []
    for path in sorted(PAGES.rglob("*.ts*")):
        if path in PAGE_LISTS or (PAGES / "bots") in path.parents or "node_modules" in path.parts:
            continue
        for target in _TS_IMPORT.findall(path.read_text(encoding="utf-8")):
            if target not in ("@/bots/cases", "@/bots/registry"):
                found.append(f"{path.relative_to(ROOT)}: {target}")
    check("only the lists of chatbots are imported", found, [])


def test_the_check_catches_a_platform_file_importing_a_chatbot(check, tmp_path):
    (tmp_path / "leaky.py").write_text(
        "def f():\n    from shalamar_paediatrics.engine import Engine\n    return Engine\n"
    )
    (tmp_path / "clean.py").write_text("from shalamar import plug\n")
    check("caught, even inside a function", platform_imports_of_chatbots(tmp_path, {"shalamar_paediatrics"}),
          [f"{tmp_path / 'leaky.py'}: shalamar_paediatrics"])  # fmt: skip
