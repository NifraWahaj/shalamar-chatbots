"""Field rules for the profile, blood sugar and medicine forms.

The same functions run for create and edit, and the web form mirrors them for
instant feedback. Every message is written for the patient. Nothing here says
whether a glucose value is good or bad: the limits are technical (what a meter
can show / what is physically possible), configured in config.py.
"""

import math
import re
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .. import config
from ..readings.glucose import MMOL_TO_MG_DL

try:
    from zoneinfo import ZoneInfo
    PKT = ZoneInfo(config.REMINDER_TIMEZONE)
except Exception:  # no tz database: Pakistan has no daylight saving, UTC+5 is exact
    PKT = timezone(timedelta(hours=5), "PKT")


def now_pk() -> datetime:
    return datetime.now(PKT)


class ValidationError(Exception):
    """One or more fields are invalid. errors: {field: patient-friendly message}."""

    def __init__(self, errors: Dict[str, str], code: str = "invalid"):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors
        self.code = code


class NeedsConfirmation(Exception):
    """Technically possible but unusual: the patient must confirm before saving."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


def _text(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


# ============================================================================ profile

GENDERS = ("Female", "Male", "Other")
_NAME = re.compile(r"^[^\W\d_]+(?:[ .'\-]+[^\W\d_]+)*\.?$")


def clean_cnic(raw: Any) -> Optional[str]:
    """'3520212345671' / '35202-1234567-1' -> '35202-1234567-1'; None if not a CNIC."""
    s = _text(raw)
    if not re.fullmatch(r"[\d\- ]+", s or "x"):
        return None
    digits = re.sub(r"\D", "", s)
    if len(digits) != 13 or digits[0] == "0":
        return None
    if "-" in s and not re.fullmatch(r"\d{5}-\d{7}-\d", s.replace(" ", "")):
        return None
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def clean_phone(raw: Any) -> Optional[str]:
    """Pakistani mobile number in any common form -> '+923001234567'; None otherwise."""
    s = re.sub(r"[\s\-()]", "", _text(raw))
    if not re.fullmatch(r"\+?\d+", s or "x"):
        return None
    if s.startswith("+92"):
        rest = s[3:]
    elif s.startswith("0092"):
        rest = s[4:]
    elif s.startswith("92") and len(s) == 12:
        rest = s[2:]
    elif s.startswith("03") and len(s) == 11:
        rest = s[1:]
    elif s.startswith("3") and len(s) == 10:
        rest = s
    else:
        return None
    if not re.fullmatch(r"3\d{9}", rest):
        return None
    return "+92" + rest


def phone_local(e164: str) -> str:
    """'+923001234567' -> '0300-1234567' (how patients write it)."""
    if e164 and e164.startswith("+92") and len(e164) == 13:
        return f"0{e164[3:6]}-{e164[6:]}"
    return e164 or ""


def validate_profile(data: Dict[str, Any]) -> Dict[str, Any]:
    errors: Dict[str, str] = {}
    name = _text(data.get("full_name"))
    if not name:
        errors["full_name"] = "Please enter your full name."
    elif len(name) < 3 or len(name) > 60 or not _NAME.match(name):
        errors["full_name"] = "Please enter your name using letters only (3 to 60 characters)."

    gender = _text(data.get("gender"))
    if gender not in GENDERS:
        errors["gender"] = "Please choose your gender."

    age_raw = _text(data.get("age"))
    age = None
    if not age_raw:
        errors["age"] = "Please enter your age."
    elif not re.fullmatch(r"\d{1,3}", age_raw):
        errors["age"] = "Please enter your age in years, using numbers only."
    else:
        age = int(age_raw)
        if not 1 <= age <= 120:
            errors["age"] = "Please enter an age between 1 and 120."

    cnic = clean_cnic(data.get("cnic"))
    if not _text(data.get("cnic")):
        errors["cnic"] = "Please enter your CNIC number."
    elif cnic is None:
        errors["cnic"] = "Please enter a valid 13-digit CNIC, for example 35202-1234567-1."

    phone = clean_phone(data.get("phone"))
    if not _text(data.get("phone")):
        errors["phone"] = "Please enter your mobile number."
    elif phone is None:
        errors["phone"] = "Please enter a valid Pakistani mobile number, for example 0300-1234567."

    if errors:
        raise ValidationError(errors)
    return {"full_name": name, "gender": gender, "age": age, "cnic": cnic, "phone": phone}


_TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "madam", "mst", "syed", "syeda"}


def first_name(full_name: str) -> str:
    parts = [p for p in re.split(r"\s+", full_name or "") if p]
    for p in parts:
        if p.strip(".").lower() not in _TITLES:
            return p
    return parts[0] if parts else ""


# ============================================================================ dates

def parse_date(raw: Any, field: str, errors: Dict[str, str], label: str = "date") -> Optional[date]:
    s = _text(raw)
    if not s:
        errors[field] = f"Please choose a {label}."
        return None
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            raise ValueError
        d = date.fromisoformat(s)
    except ValueError:
        errors[field] = f"Please choose a valid {label}."
        return None
    if d.year < 2000 or d.year > 2100:
        errors[field] = f"Please choose a valid {label}."
        return None
    return d


def parse_time(raw: Any, field: str, errors: Dict[str, str]) -> Optional[str]:
    s = _text(raw)
    if not s:
        errors[field] = "Please choose a time."
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", s)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        errors[field] = "Please choose a valid time."
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


# ============================================================================ blood sugar

UNITS = ("mg/dL", "mmol/L")
CATEGORIES = [
    ("fasting", "Fasting"),
    ("before_breakfast", "Before breakfast"),
    ("after_breakfast", "After breakfast"),
    ("before_lunch", "Before lunch"),
    ("after_lunch", "After lunch"),
    ("before_dinner", "Before dinner"),
    ("after_dinner", "After dinner"),
    ("random", "Random"),
    ("other", "Other"),
]
CATEGORY_IDS = {c for c, _ in CATEGORIES}


def to_mg_dl(value: float, unit: str) -> float:
    return value * MMOL_TO_MG_DL if unit == "mmol/L" else value


def to_mmol(mg: float) -> float:
    return round(mg / MMOL_TO_MG_DL, 1)


def fmt_value(value: float, unit: str) -> str:
    return f"{value:.1f}" if unit == "mmol/L" else f"{value:.0f}"


def _mmol_range(lo: float, hi: float) -> tuple:
    """A mg/dL range in mmol/L, rounded inwards so every mmol/L value shown is inside it."""
    return math.ceil(lo / MMOL_TO_MG_DL * 10) / 10, math.floor(hi / MMOL_TO_MG_DL * 10) / 10


def glucose_limits() -> dict:
    lo, hi = config.GLUCOSE_ENTRY_LIMITS_MG_DL
    clo, chi = config.GLUCOSE_CONFIRM_OUTSIDE_MG_DL
    return {"entry_mg_dl": [lo, hi], "confirm_outside_mg_dl": [clo, chi],
            "entry_mmol": list(_mmol_range(lo, hi)), "confirm_outside_mmol": list(_mmol_range(clo, chi)),
            "mmol_decimals": config.GLUCOSE_MMOL_DECIMALS, "mmol_factor": MMOL_TO_MG_DL}


def validate_reading(data: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Clean a reading or raise ValidationError / NeedsConfirmation (unusual value, not confirmed)."""
    now = now or now_pk()
    errors: Dict[str, str] = {}

    unit = _text(data.get("unit")) or "mg/dL"
    if unit not in UNITS:
        errors["unit"] = "Please choose mg/dL or mmol/L."

    raw = data.get("value")
    if isinstance(raw, bool):
        raw = None
    s = _text(raw).replace(",", ".") if raw is not None else ""
    value = None
    if not s:
        errors["value"] = "Please enter your blood sugar value."
    elif not re.fullmatch(r"\d+(\.\d+)?", s):
        errors["value"] = "Please enter numbers only (for example 145 or 8.1)."
    else:
        decimals = len(s.split(".")[1]) if "." in s else 0
        if unit == "mg/dL" and decimals:
            errors["value"] = "mg/dL readings are whole numbers. Please remove the decimal point."
        elif unit == "mmol/L" and decimals > config.GLUCOSE_MMOL_DECIMALS:
            errors["value"] = "Please use one decimal place for mmol/L (for example 8.1)."
        else:
            value = float(s)

    d = parse_date(data.get("date"), "date", errors)
    t = parse_time(data.get("time"), "time", errors)
    if d and t:
        when = datetime.combine(d, dtime.fromisoformat(t), tzinfo=now.tzinfo)
        if when > now + timedelta(minutes=2):
            errors["time" if d == now.date() else "date"] = "This date and time is in the future. " \
                                                             "Please choose when the reading was taken."

    category = _text(data.get("category"))
    if category not in CATEGORY_IDS:
        errors["category"] = "Please choose when this reading was taken."

    notes = _text(data.get("notes"))
    if len(notes) > config.GLUCOSE_NOTES_MAX:
        errors["notes"] = f"Please keep notes under {config.GLUCOSE_NOTES_MAX} characters."

    if value is not None and "unit" not in errors:
        mg = to_mg_dl(value, unit)
        lo, hi = config.GLUCOSE_ENTRY_LIMITS_MG_DL
        if not lo <= mg <= hi:
            lo_u, hi_u = (fmt_value(x, unit) for x in ((lo, hi) if unit == "mg/dL" else _mmol_range(lo, hi)))
            errors["value"] = (f"This doesn't look like a meter reading. Please enter a value between "
                               f"{lo_u} and {hi_u} {unit}.")
    if errors:
        raise ValidationError(errors)

    mg = to_mg_dl(value, unit)
    clo, chi = config.GLUCOSE_CONFIRM_OUTSIDE_MG_DL
    if not clo <= mg <= chi and not data.get("confirm_unusual"):
        raise NeedsConfirmation("value", (
            f"{fmt_value(value, unit)} {unit} is outside the range most home meters can show. "
            "Please check you typed it correctly. If it is right, you can still save it."))
    client_id = _text(data.get("client_id"))[:64] or None
    return {"reading_date": d.isoformat(), "reading_time": t, "value": value, "unit": unit,
            "value_mg_dl": round(mg, 2), "category": category, "notes": notes or None, "client_id": client_id}


# ============================================================================ medicines

FREQUENCIES = [("once", "Once daily", 1), ("twice", "Twice daily", 2), ("three", "Three times daily", 3),
               ("custom", "Custom schedule", None)]
FREQ_COUNT = {f: n for f, _, n in FREQUENCIES}
MEAL_RELATIONS = [("before", "Before food"), ("after", "After food"), ("with", "With food"),
                  ("none", "No preference")]
MEAL_IDS = {m for m, _ in MEAL_RELATIONS}
TIME_LABEL_SUGGESTIONS = ["Morning", "Afternoon", "Evening", "Night", "After breakfast", "After lunch",
                          "After dinner", "Before bed"]


def validate_medicine(data: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    errors: Dict[str, str] = {}
    name = _text(data.get("name"))
    if not name:
        errors["name"] = "Please enter the medicine name."
    elif len(name) > 80:
        errors["name"] = "Please keep the medicine name under 80 characters."

    dose = _text(data.get("dose"))
    if not dose:
        errors["dose"] = "Please enter the dose exactly as prescribed (for example 500 mg, 10 units or 1 tablet)."
    elif len(dose) > 40:
        errors["dose"] = "Please keep the dose under 40 characters."

    freq = _text(data.get("frequency"))
    if freq not in FREQ_COUNT:
        errors["frequency"] = "Please choose how often you take this medicine."

    raw_times = data.get("times")
    times: List[Dict[str, Optional[str]]] = []
    if not isinstance(raw_times, list) or not raw_times:
        errors["times"] = "Please set a reminder time."
    else:
        expected = FREQ_COUNT.get(freq)
        if expected is not None and len(raw_times) != expected:
            errors["times"] = f"Please set {expected} reminder time{'s' if expected > 1 else ''}."
        elif freq == "custom" and not 1 <= len(raw_times) <= config.REMINDER_CUSTOM_MAX_TIMES:
            errors["times"] = f"A custom schedule can have 1 to {config.REMINDER_CUSTOM_MAX_TIMES} reminders a day."
        for i, item in enumerate(raw_times):
            item = item if isinstance(item, dict) else {"time": item}
            terr: Dict[str, str] = {}
            t = parse_time(item.get("time"), "t", terr)
            if terr:
                errors[f"times.{i}"] = "Please set this reminder time."
                continue
            label = _text(item.get("label"))
            if len(label) > 30:
                errors[f"times.{i}"] = "Please keep the label under 30 characters."
                continue
            times.append({"time": t, "label": label or None})
        seen = [t["time"] for t in times]
        if len(set(seen)) != len(seen):
            errors["times"] = "Two reminders have the same time. Please choose different times."

    meal = _text(data.get("meal_relation")) or "none"
    if meal not in MEAL_IDS:
        errors["meal_relation"] = "Please choose one of the options."

    start = parse_date(data.get("start_date"), "start_date", errors, "start date")
    end = None
    if _text(data.get("end_date")):
        end = parse_date(data.get("end_date"), "end_date", errors, "end date")
        if start and end and end < start:
            errors["end_date"] = "The end date can't be before the start date."

    if errors:
        raise ValidationError(errors)
    times.sort(key=lambda x: x["time"])
    return {"name": name, "dose": dose, "frequency": freq, "times": times, "meal_relation": meal,
            "start_date": start.isoformat(), "end_date": end.isoformat() if end else None,
            "client_id": _text(data.get("client_id"))[:64] or None}


def time_12h(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{(h + 11) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}"
