"""The platform and every chatbot keep a change log, in the same form, beside their pyproject.toml.

    uv run pytest tests/features/test_changelogs.py

`CHANGELOG.md` has a heading for each version, newest first: `## 2.1.0 (28 December 2026)`, or
`## 2.1.0 (not released)` until it is. The newest is the version in pyproject.toml, so neither can change
without the other. A chatbot is found by its folder in bots/; none is named here.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the project folder
_HEADING = re.compile(r"^## (.*)$", re.MULTILINE)
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+) \((?:not released|\d{1,2} [A-Z][a-z]+ \d{4})\)")


def _packages() -> list[Path]:
    """The platform's folder, and each chatbot's."""
    return [ROOT, *sorted(p.parent for p in (ROOT / "bots").glob("*/pyproject.toml"))]


def problems(folder: Path) -> list[str]:
    log = folder / "CHANGELOG.md"
    if not log.is_file():
        return ["no CHANGELOG.md"]
    headings = _HEADING.findall(log.read_text(encoding="utf-8"))
    found = [(h, _VERSION.fullmatch(h.strip())) for h in headings]
    if wrong := [h for h, m in found if m is None]:
        return [f"not a version and a date: {h!r}" for h in wrong]
    versions = [tuple(int(n) for n in m.groups()) for _, m in found if m]
    if not versions:
        return ["no version"]
    out = []
    if versions != sorted(set(versions), reverse=True):
        out.append("versions are not newest first, each once")
    package = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    newest = ".".join(map(str, versions[0]))
    if newest != package:
        out.append(f"newest is {newest}, pyproject.toml says {package}")
    return out


def test_the_platform_and_every_chatbot_have_a_change_log(check):
    for folder in _packages():
        check(f"{folder.relative_to(ROOT)}: its change log matches its version", problems(folder), [])


def test_a_wrong_change_log_is_caught(check, tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.1.0"\n', encoding="utf-8")
    check("none at all", problems(tmp_path), ["no CHANGELOG.md"])

    def written(text: str) -> list[str]:
        (tmp_path / "CHANGELOG.md").write_text(text, encoding="utf-8")
        return problems(tmp_path)

    check("no version in it", written("# Change log\n"), ["no version"])
    check("a heading of another form", written("## Next\n"), ["not a version and a date: 'Next'"])
    check(
        "the version was raised, the log was not",
        written("## 1.0.0 (1 January 2027)\n"),
        ["newest is 1.0.0, pyproject.toml says 1.1.0"],
    )
    check(
        "oldest first",
        written("## 1.0.0 (1 January 2027)\n## 1.1.0 (not released)\n"),
        ["versions are not newest first, each once", "newest is 1.0.0, pyproject.toml says 1.1.0"],
    )
    check("a right one", written("## 1.1.0 (not released)\n## 1.0.0 (1 January 2027)\n"), [])
