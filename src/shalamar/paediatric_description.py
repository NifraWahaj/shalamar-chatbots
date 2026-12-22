"""What the platform says and shows about the paediatric chatbot (src/shalamar/plug.py): its own
words, kept with it rather than in the platform. Its Urdu is in knowledge/urdu.yaml."""

from __future__ import annotations

import yaml

from shalamar.engine import RULES_PATH
from shalamar.plug import Description

PROGRAMME = "paediatrics"


def _unavailable() -> str:
    """The rulebook's "not available" line, the one the chatbot itself sends when paused."""
    rules = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    return str(rules["availability"]["paused_all"])


DESCRIPTION = Description(
    programme=PROGRAMME,
    name="Child's illness",
    menu_line="Child's illness (2 months to 5 years)",
    button="Child's illness",
    pick_words=frozenset({"child", "child's illness"}),
    register_line="Please register at Shalamar's paediatrics desk first.",
    case_prefix="P",
    unavailable_line=_unavailable(),
)
