"""The words the rules are written in: a verdict, a condition, the answers so far."""

from __future__ import annotations

from typing import Any

# Every condition is one of these. UNKNOWN is not a missing value: it is a clinical state of its own.
TRUE, FALSE, UNKNOWN = "TRUE", "FALSE", "UNKNOWN"

# A part of the rulebook, as its YAML gives it.
Rules = dict[str, Any]
# A condition of the rulebook: a sign's name, or one operator with what it applies to.
Condition = str | Rules
# The answers of a check: sign -> True, False, None ("not sure") or a number. Not asked yet: not there.
Facts = dict[str, Any]
# How each answer was obtained: sign -> "asked_parent", "asked_coached"...
Sources = dict[str, str]
# Two ways an answer is come by (a source) that the code itself writes, beside those of the rulebook's
# `confidence`: a measurement the family has not taken, and a sign a reading answered (`opens`).
NOT_MEASURED = "not_measured"
FROM_READING = "from_reading"
