"""What the platform says and shows about the paediatric chatbot (src/shalamar/plug.py): its own
words, kept with it rather than in the platform. Its Urdu is in knowledge/urdu.yaml."""

from __future__ import annotations

import yaml

from shalamar.engine import RULES_PATH
from shalamar.plug import Description

PROGRAMME = "paediatrics"


_RULES = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
_CONSENT = _RULES["consent"]


DESCRIPTION = Description(
    programme=PROGRAMME,
    name="Child's illness",
    menu_line="Child's illness (2 months to 5 years)",
    button="Child's illness",
    pick_words=frozenset({"child", "child's illness"}),
    register_line="Please register at Shalamar's paediatrics desk first.",
    case_prefix="P",
    consent=_CONSENT["text"],
    consent_agree=_CONSENT["agree"],
    consent_decline=_CONSENT["decline"],
    consent_thanks=_CONSENT["thanks"],
    consent_declined=_CONSENT["declined"],
    # Its case list shows its own colours and words (src/shalamar/admin.py), so none are needed here.
    stopped_line=str(_RULES["availability"]["stopped"]),
    resumed_line=str(_RULES["availability"]["resumed"]),
    staff_messages=tuple(dict(m) for m in _RULES.get("staff_messages", [])),
    # It still answers an emergency from a family staff have stopped, and keeps the rest itself.
    answers_while_held=True,
)
