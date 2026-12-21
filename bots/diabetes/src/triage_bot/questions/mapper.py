"""Map a patient's answer to a structured question into facts.

Fixed options map directly to state with no model involved. Only the
"Other / type your answer" path (or a typed reply that matches no option)
goes to the NLU layer, and that is handled by the orchestrator.

Multi-select rules:
  - each ticked box sets its own variable TRUE (atomic variables, never a
    combined "symptoms" string)
  - "None of these" sets only the options shown in THIS question to FALSE;
    every other variable in the system stays UNKNOWN
  - boxes that were shown but not ticked are FALSE for this question only
    (config.UNSELECTED_OPTIONS_MEAN_FALSE)
  - "I'm not sure" sets the shown options to UNKNOWN
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .. import config
from ..readings.glucose import parse_reading, with_unit
from ..state.manager import Fact
from ..state.models import GlucoseReading, PatientState, Tri
from .definitions import NO_ALIASES, NONE_ALIASES, NOT_SURE_ALIASES, YES_ALIASES, Option, Question


@dataclass
class ReadingUpdate:
    """What a glucose answer did.

    action  "record"     reading is the new reading
            "none"       no reading is available (cannot check / unit unknown)
            "need_unit"  a number that could be mg/dL or mmol/L; ask the unit
            "unreadable" the reply could not be read as a meter reading
    """

    action: str
    reading: Optional[GlucoseReading] = None
    pending: Optional[dict] = None
    note: str = ""

    def to_dict(self) -> dict:
        return {"action": self.action, "reading": self.reading.to_dict() if self.reading else None,
                "pending": self.pending, "note": self.note}


@dataclass
class MappedAnswer:
    facts: List[Fact] = field(default_factory=list)
    selected: List[str] = field(default_factory=list)
    free_text: Optional[str] = None  # goes to NLU when the patient chose "other"
    reading: Optional[ReadingUpdate] = None


def presented_options(question: Question, state: PatientState) -> List[Option]:
    """Options actually shown to the patient.

    For multi-select questions only boxes whose variable is still UNKNOWN are
    shown, so the patient is never asked again about something already known
    and an un-ticked box cannot overwrite an earlier TRUE.
    """
    if question.kind == "single":
        return list(question.options)
    out = []
    for o in question.options:
        if o.var is None or state.get(o.var) == Tri.UNKNOWN:
            out.append(o)
    return out


def presented_variables(question: Question, state: PatientState) -> List[str]:
    return [o.var for o in presented_options(question, state) if o.var] if question.kind == "multi" \
        else list(question.affects)


def map_glucose_answer(question: Question, option_ids: Sequence[str], text: Optional[str],
                       state: Optional[PatientState]) -> MappedAnswer:
    """Deterministic mapping for the reading questions (no model involved)."""
    ans = MappedAnswer(selected=list(option_ids))
    oid = option_ids[0] if option_ids else None
    if question.id == "glucose_unit":
        pending = state.glucose_pending if state is not None else None
        if oid in ("mg_dl", "mmol_l") and pending:
            unit = "mg/dL" if oid == "mg_dl" else "mmol/L"
            ans.reading = ReadingUpdate("record", with_unit(pending["value"], unit, pending.get("raw", "")),
                                        note=f"unit given as {unit}")
        else:
            ans.reading = ReadingUpdate("none", note="unit not known, so the reading cannot be used")
        return ans
    if oid == "hi":
        ans.reading = ReadingUpdate("record", GlucoseReading(kind="HI", raw="HI"))
    elif oid == "lo":
        ans.reading = ReadingUpdate("record", GlucoseReading(kind="LO", raw="LO"))
    elif oid == "cannot_check":
        ans.reading = ReadingUpdate("none", note="cannot check right now")
    else:
        res = parse_reading(text)
        if res.status == "reading":
            ans.reading = ReadingUpdate("record", res.reading, note=res.note)
        elif res.status == "needs_unit":
            ans.reading = ReadingUpdate("need_unit", pending={"value": res.value, "raw": (text or "").strip()},
                                        note=res.note)
        else:
            ans.reading = ReadingUpdate("unreadable", note=res.note or "no number found")
    return ans


def map_answer(question: Question, shown: Sequence[Option], option_ids: Sequence[str],
               other_text: Optional[str] = None, state: Optional[PatientState] = None) -> MappedAnswer:
    src = f"answer:{question.id}"
    if question.id in ("glucose_value", "glucose_unit"):
        return map_glucose_answer(question, option_ids, other_text, state)
    ans = MappedAnswer(selected=list(option_ids))
    if question.kind == "single":
        oid = option_ids[0] if option_ids else "other"
        opt = question.option(oid)
        if opt is None or oid == "other":
            ans.free_text = (other_text or "").strip() or None
            return ans
        for var, val in opt.sets:
            ans.facts.append(Fact(var, Tri.parse(val), "answer", src))
        return ans

    shown_vars = [o.var for o in shown if o.var]
    chosen = set(option_ids)
    ticked = [v for v in shown_vars if v in chosen]
    if "not_sure" in chosen and not ticked:
        for v in shown_vars:
            ans.facts.append(Fact(v, Tri.UNKNOWN, "answer", src))
    else:
        for v in ticked:
            ans.facts.append(Fact(v, Tri.TRUE, "answer", src))
        explicit_none = "none" in chosen and not ticked
        submitted_list = bool(ticked) or "other" in chosen
        if explicit_none or (submitted_list and config.UNSELECTED_OPTIONS_MEAN_FALSE):
            for v in shown_vars:
                if v not in chosen:
                    ans.facts.append(Fact(v, Tri.FALSE, "answer", src))
    if "other" in chosen:
        ans.free_text = (other_text or "").strip() or None
    return ans


_PUNCT = re.compile(r"[^\w\s'+-]")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", text.lower())).strip()


def parse_typed_answer(question: Question, shown: Sequence[Option], text: str) -> Optional[List[str]]:
    """Interpret a typed reply as option ids, or return None to route it to NLU.

    Accepts option numbers ("2", "1, 3"), option labels, and short yes / no /
    not sure replies (including common Urdu-English forms such as "haan",
    "nahi", "pata nahi"). Anything else is free text.
    """
    t = _norm(text)
    if not t:
        return None
    if question.kind == "glucose":
        # a typed number is the reading itself, never an option number
        for o in shown:
            if t == _norm(o.label) or t in o.aliases:
                return [o.id]
        return None
    nums = re.fullmatch(r"\d+(?:\s*(?:,|and|\s)\s*\d+)*", t)
    if nums:
        idx = [int(n) for n in re.findall(r"\d+", t)]
        if all(1 <= i <= len(shown) for i in idx):
            ids = [shown[i - 1].id for i in idx]
            return ids if question.kind == "multi" else ids[:1]
        return None
    for o in shown:
        if t == _norm(o.label) or t in o.aliases:
            return [o.id]
    if question.kind == "multi":
        # a plain "no" to "which of these ..." means none of the listed options
        if (t in NONE_ALIASES or t in NO_ALIASES) and question.option("none"):
            return ["none"]
        if t in NOT_SURE_ALIASES and question.option("not_sure"):
            return ["not_sure"]
        return None
    words = t.split()
    # "yes but ..." carries extra meaning, so it goes to the NLU layer
    if len(words) <= 4 and not {"but", "though", "except"} & set(words):
        head = words[0]
        if t in NOT_SURE_ALIASES or " ".join(words[:2]) in ("not sure", "pata nahi"):
            return ["not_sure"] if question.option("not_sure") else None
        if head in YES_ALIASES and question.option("yes"):
            return ["yes"]
        if head in NO_ALIASES and question.option("no"):
            return ["no"]
    return None
