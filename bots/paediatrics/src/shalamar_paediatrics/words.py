"""This chatbot's lines, by id (its catalogue: languages/lines.yaml, src/shalamar/lines.py)."""

from shalamar import lines
from shalamar_paediatrics.paths import LANGUAGES

say = lines.lookup(LANGUAGES)


def pair(line_id: str) -> tuple[str, str]:
    """A line in English and Urdu together, as printed or read out at the desk."""
    return lines.pair(LANGUAGES, line_id)
