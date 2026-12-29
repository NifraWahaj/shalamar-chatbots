"""This chatbot's lines, by id (its catalogue: languages/lines.yaml, src/shalamar/lines.py)."""

from shalamar import lines
from shalamar_paediatrics.paths import LANGUAGES

say = lines.lookup(LANGUAGES)


def in_each(line_id: str) -> tuple[str, ...]:
    """A line in every language it is agreed in, as staff read it out to a family."""
    return lines.in_each(LANGUAGES, line_id)
