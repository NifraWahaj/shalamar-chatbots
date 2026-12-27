"""This chatbot's catalogue of lines (languages/lines.yaml, src/shalamar/lines.py): every line is
used, every line named is there, and no two entries say the same words.

    uv run pytest bots/paediatrics/tests/features/test_line_catalogue.py
"""

from shalamar import lines
from shalamar.paths import ROOT
from shalamar_paediatrics.paths import LANGUAGES

HOME = LANGUAGES.parent
PLATFORM = ROOT / "languages"


def test_catalogue(check):
    check("problems", lines.problems(LANGUAGES, [HOME / "src", HOME / "knowledge"]), [])


def test_one_address(check):
    """The hospital's address is the platform's (emergency.place.address): where this chatbot writes
    it inside a longer line, it is word for word the same, in each language."""
    place = lines.catalogue(PLATFORM)["emergency.place.address"]
    contact = lines.catalogue(LANGUAGES)["tiers.contact"]
    check("in English", place["en"] in contact["en"], True)
    check("in Urdu", place["ur"] in contact["ur"], True)
