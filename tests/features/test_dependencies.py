"""Every package the platform and its chatbots depend on is named with a version range, so a new
release can only arrive through the lock file (uv.lock), never by surprise.

    uv run pytest tests/features/test_dependencies.py

Covers the root pyproject.toml and every workspace member's (each chatbot under bots/): their
dependencies, optional dependencies, dependency groups and build requirements. A workspace member
itself (tool.uv.sources, workspace = true) needs no version: it is this repository's own code.
"""

import tomllib
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement

ROOT = Path(__file__).resolve().parents[2]


def _projects() -> list[Path]:
    root = tomllib.loads((ROOT / "pyproject.toml").read_text())
    members = root.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    found = [ROOT / "pyproject.toml"]
    for pattern in members:
        found += sorted(p / "pyproject.toml" for p in ROOT.glob(pattern) if (p / "pyproject.toml").is_file())
    return found


def _workspace_names() -> set[str]:
    sources = tomllib.loads((ROOT / "pyproject.toml").read_text()).get("tool", {}).get("uv", {}).get("sources", {})
    return {name.lower() for name, source in sources.items() if isinstance(source, dict) and source.get("workspace")}


def _requirements(data: dict) -> list[tuple[str, str]]:
    """(where, requirement) for everything one pyproject.toml asks for."""
    project = data.get("project", {})
    out = [("dependencies", r) for r in project.get("dependencies", [])]
    for extra, reqs in project.get("optional-dependencies", {}).items():
        out += [(f"optional-dependencies.{extra}", r) for r in reqs]
    for group, reqs in data.get("dependency-groups", {}).items():
        out += [(f"dependency-groups.{group}", r) for r in reqs if isinstance(r, str)]  # skips include-group
    out += [("build-system.requires", r) for r in data.get("build-system", {}).get("requires", [])]
    return out


def unversioned(path: Path, workspace: set[str]) -> list[str]:
    problems = []
    for where, text in _requirements(tomllib.loads(path.read_text())):
        try:
            req = Requirement(text)
        except InvalidRequirement as exc:
            problems.append(f"{where}: {text!r} cannot be read ({exc})")
            continue
        if not req.specifier and not req.url and req.name.lower() not in workspace:
            problems.append(f"{where}: {req.name} has no version range")
    return problems


def test_every_chatbot_s_pyproject_is_found(check):
    """A chatbot's folder left out of the workspace would go unchecked."""
    on_disk = [ROOT / "pyproject.toml", *(ROOT / "bots").glob("*/pyproject.toml")]
    check(
        "the platform and every chatbot in bots/",
        sorted(str(p.relative_to(ROOT)) for p in _projects()),
        sorted(str(p.relative_to(ROOT)) for p in on_disk),
    )


def test_every_dependency_has_a_version_range(check):
    workspace = _workspace_names()
    for path in _projects():
        check(f"{path.relative_to(ROOT)}: every dependency has a version range", unversioned(path, workspace), [])


def test_a_dependency_with_no_version_is_caught(check, tmp_path):
    bad = tmp_path / "pyproject.toml"
    bad.write_text(
        '[project]\nname = "x"\ndependencies = ["httpx", "fastapi>=0.1", "sample-bot"]\n'
        '[dependency-groups]\ntest = ["pytest", {include-group = "other"}]\n'
    )
    check(
        "the two unversioned ones, not the workspace member",
        unversioned(bad, {"sample-bot"}),
        ["dependencies: httpx has no version range", "dependency-groups.test: pytest has no version range"],
    )
