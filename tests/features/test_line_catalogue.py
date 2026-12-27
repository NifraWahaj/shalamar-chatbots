"""The platform's catalogue of lines (languages/lines.yaml, src/shalamar/lines.py): every line is
used, every line named is there, and no two entries say the same words.

    uv run pytest tests/features/test_line_catalogue.py
"""

from shalamar import lines
from shalamar.paths import ROOT


def test_platform_catalogue(check):
    check("problems", lines.problems(ROOT / "languages", [ROOT / "src", ROOT / "knowledge"]), [])


def test_what_it_finds(check, tmp_path):
    (tmp_path / "lines.yaml").write_text(
        'a.one: {en: "Hello."}\na.two: {en: "Hello."}\na.unused: {en: "Bye."}\n', encoding="utf-8"
    )
    (tmp_path / "code.py").write_text('say("a.one")\nsay("a.missing")\nKEYS = ["a.two"]\n', encoding="utf-8")
    check("each problem", lines.problems(tmp_path, [tmp_path]), [
        "a.unused: not used", "a.missing: named, but not in lines.yaml", "a.two: the same words as a.one",
    ])  # fmt: skip
