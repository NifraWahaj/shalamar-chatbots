"""Deterministic blood glucose reading parser. No language model is involved.

Input is what the patient typed or tapped for their meter reading:
  "145", "145 mg/dl", "8.1 mmol", "HI", "LO", "my sugar is 420"

Output is a GlucoseReading normalised to mg/dL, or a reason it could not be
read. The thresholds the rules compare against are the clinician's and live in
rules/definitions.py; this module only turns text into a number.

Units
  mg/dL is the unit used on most meters in Pakistan. mmol/L is converted with
  the standard factor 18 (1 mmol/L glucose = 18 mg/dL).
  A number with no unit:
    34 or more      read as mg/dL (no meter shows 34 mmol/L or more - it shows HI)
    below 34        could be either unit; the patient is asked which. Reading it
                    the wrong way would put a severe low in the high band or the
                    reverse, so the bot never guesses.

Unusual values
  Home meters display roughly 20-600 mg/dL (1.1-33.3 mmol/L) and show LO / HI
  outside that. A number outside that range is kept (it still lands in the
  lowest or highest clinical band, so the more urgent advice applies, G4) and
  flagged `out_of_meter_range` in the audit. Zero, negative, several different
  numbers, or more than 2000 cannot be a meter reading; the patient is asked
  again.
"""

import re
from dataclasses import dataclass
from typing import Optional

from ..state.models import GlucoseReading

MMOL_TO_MG_DL = 18.0
UNIT_AMBIGUOUS_BELOW = 34          # unitless numbers below this need the unit
METER_RANGE_MG_DL = (20.0, 600.0)  # typical home meter display range
MAX_PLAUSIBLE_ENTRY = 2000.0

_NUM = r"\d+(?:\.\d+)?"
_MMOL = re.compile(r"mmol")
_MG = re.compile(r"\bmg\b|mg\s*/\s*dl|mgdl|\bmg/")
_HI = re.compile(r"^\s*(meter\s+)?(hi|high|shows\s+hi|says\s+hi|reads\s+hi)\s*[.!]?\s*$|"
                 r"\b(shows|says|reads|showing|saying|reading)\s+['\"]?hi\b")
_LO = re.compile(r"^\s*(meter\s+)?(lo|shows\s+lo|says\s+lo|reads\s+lo)\s*[.!]?\s*$|"
                 r"\b(shows|says|reads|showing|saying|reading)\s+['\"]?lo\b")

# free text: a number is only taken as a reading when it follows a glucose word,
# and not when it counts something else ("I had sugar 3 times")
_FREE = re.compile(
    r"\b(sugar|glucose|reading|bsr|rbs|fbs|bsf|meter|glucometer|level)\b"
    r"(?:\s+(?:level|reading|test))?\s*(?:is|was|of|at|reads|shows|says|=|:|-)?\s*"
    r"(?:about|around|approx\.?|nearly|almost)?\s*"
    rf"({_NUM})\s*(mg\s*/?\s*dl|mgdl|mg|mmol(?:\s*/?\s*l)?)?"
    r"(?!\s*(?:times|x\b|teaspoons?|spoons?|tsp|g\b|grams?|ml|glass|minutes?|mins?|hours?|hrs?|days?|weeks?))"
)
_FREE_HI = re.compile(r"\b(meter|glucometer|reading|sugar)\b.{0,20}\b(shows|says|reads|showing)\s+['\"]?hi\b")
_FREE_LO = re.compile(r"\b(meter|glucometer|reading|sugar)\b.{0,20}\b(shows|says|reads|showing)\s+['\"]?lo\b")


@dataclass(frozen=True)
class ParseResult:
    status: str  # "reading" | "needs_unit" | "invalid" | "none"
    reading: Optional[GlucoseReading] = None
    value: Optional[float] = None  # the number, when status == "needs_unit"
    note: str = ""


def make_reading(value: float, unit: str, raw: str) -> GlucoseReading:
    mg = value * MMOL_TO_MG_DL if unit == "mmol/L" else value
    lo, hi = METER_RANGE_MG_DL
    return GlucoseReading(kind="value", mg_dl=round(mg, 1), unit=unit, raw=raw, entered_value=value,
                          out_of_meter_range=not (lo <= mg <= hi))


def _unit(text: str) -> Optional[str]:
    mm, mg = bool(_MMOL.search(text)), bool(_MG.search(text))
    if mm and mg:
        return "both"
    return "mmol/L" if mm else ("mg/dL" if mg else None)


def _from_number(value: float, unit: Optional[str], raw: str) -> ParseResult:
    if value <= 0 or value > MAX_PLAUSIBLE_ENTRY:
        return ParseResult("invalid", note="not a possible meter reading")
    if unit is None:
        if value < UNIT_AMBIGUOUS_BELOW:
            return ParseResult("needs_unit", value=value, note="unit could be mg/dL or mmol/L")
        unit = "mg/dL"
    return ParseResult("reading", reading=make_reading(value, unit, raw))


def parse_reading(text: Optional[str]) -> ParseResult:
    """Parse a reply to the 'type your reading' question."""
    raw = (text or "").strip()
    t = raw.lower()
    if not t:
        return ParseResult("none")
    if _HI.search(t):
        return ParseResult("reading", reading=GlucoseReading(kind="HI", raw=raw))
    if _LO.search(t):
        return ParseResult("reading", reading=GlucoseReading(kind="LO", raw=raw))
    nums = {float(n) for n in re.findall(_NUM, t.replace(",", " "))}
    if not nums:
        return ParseResult("none")
    if re.search(r"-\s*\d", t):
        return ParseResult("invalid", note="negative number or a range")
    if len(nums) > 1:
        return ParseResult("invalid", note="more than one number")
    unit = _unit(t)
    if unit == "both":
        return ParseResult("invalid", note="two units given")
    return _from_number(nums.pop(), unit, raw)


def extract_from_free_text(text: Optional[str]) -> ParseResult:
    """Find a reading volunteered in a free-text message ('my sugar is 420')."""
    raw = (text or "").strip()
    t = raw.lower()
    if not t:
        return ParseResult("none")
    if _FREE_HI.search(t):
        return ParseResult("reading", reading=GlucoseReading(kind="HI", raw=raw))
    if _FREE_LO.search(t):
        return ParseResult("reading", reading=GlucoseReading(kind="LO", raw=raw))
    matches = list(_FREE.finditer(t))
    values = {float(m.group(2)) for m in matches}
    if len(values) != 1:
        return ParseResult("none")
    m = matches[-1]
    unit_text = m.group(3) or ""
    unit = "mmol/L" if "mmol" in unit_text else ("mg/dL" if unit_text else None)
    return _from_number(float(m.group(2)), unit, m.group(0).strip())


def with_unit(value: float, unit: str, raw: str = "") -> GlucoseReading:
    """Complete a unit-less number once the patient has said which unit it was."""
    return make_reading(value, unit, raw or f"{value:g}")
