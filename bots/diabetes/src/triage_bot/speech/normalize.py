"""Turn an Urdu script into exactly what the voice should say.

Piper reads Urdu through eSpeak-ng's "ur" phonemizer, which does not reliably
read Latin abbreviations, units, Urdu-Indic digits or ranges (checked: "۱۵"
is dropped, "1122" is read as one thousand one hundred and twenty-two,
"mg/dL" is spelled out in English letters, "3-4" loses the "to"). So every
number, unit and abbreviation is converted to Urdu words here, before
synthesis, and to_speech() refuses to return text that still contains a Latin
letter or a digit. That makes pronunciation a tested, deterministic step rather
than something left to the voice model.

    to_speech(script)  ->  "...ستر ملی گرام فی ڈیسی لیٹر سے کم..."
    segments(spoken)   ->  sentence-sized pieces, each cached as audio
"""

import re
from typing import List, Tuple

_ONES = ("صفر ایک دو تین چار پانچ چھ سات آٹھ نو دس گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس بیس "
         "اکیس بائیس تئیس چوبیس پچیس چھبیس ستائیس اٹھائیس انتیس تیس اکتیس بتیس تینتیس چونتیس پینتیس چھتیس "
         "سینتیس اڑتیس انتالیس چالیس اکتالیس بیالیس تینتالیس چوالیس پینتالیس چھیالیس سینتالیس اڑتالیس انچاس "
         "پچاس اکاون باون ترپن چون پچپن چھپن ستاون اٹھاون انسٹھ ساٹھ اکسٹھ باسٹھ تریسٹھ چونسٹھ پینسٹھ چھیاسٹھ "
         "سڑسٹھ اڑسٹھ انہتر ستر اکہتر بہتر تہتر چوہتر پچہتر چھہتر ستتر اٹھہتر اناسی اسی اکاسی بیاسی تراسی "
         "چوراسی پچاسی چھیاسی ستاسی اٹھاسی نواسی نوے اکانوے بانوے ترانوے چورانوے پچانوے چھیانوے ستانوے "
         "اٹھانوے ننانوے").split()
assert len(_ONES) == 100

_DIGIT = _ONES[:10]

# applied in order, before numbers are converted (so "HbA1c" never becomes "HbAایکc")
_TERMS: List[Tuple[str, str]] = [
    (r"Rescue\s*1122", "ریسکیو ون ون ٹو ٹو"),
    (r"ریسکیو\s*1122", "ریسکیو ون ون ٹو ٹو"),
    (r"\b1122\b", "ون ون ٹو ٹو"),
    (r"\bHbA1c\b", "ایچ بی اے ون سی"),
    (r"\bmg\s*/\s*dL\b", "ملی گرام فی ڈیسی لیٹر"),
    (r"\bmg\s*/\s*dl\b", "ملی گرام فی ڈیسی لیٹر"),
    (r"\bmmol\s*/\s*[Ll]\b", "ملی مول فی لیٹر"),
    (r"\bmmol\b", "ملی مول"),
    (r"\bOPD\b", "او پی ڈی"),
    (r"\bBHU\b", "بی ایچ یو"),
    (r"\bSiDER\b", "سائیڈر"),
    (r"\bHI\b", "ہائی"),
    (r"\bLO\b", "لو"),
    (r"(?<=\d)\s*cm\b", " سینٹی میٹر"),
    (r"(?<=\d)\s*ml\b", " ملی لیٹر"),
    (r"\brestart\b", "ری اسٹارٹ"),
]

_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_LEFTOVER = re.compile(r"[A-Za-z0-9]")


def number_words(n: int) -> str:
    """Urdu words for a whole number, as said in Pakistan (lakh / crore)."""
    if n < 0:
        return "منفی " + number_words(-n)
    if n < 100:
        return _ONES[n]
    parts = []
    for size, word in ((10_000_000, "کروڑ"), (100_000, "لاکھ"), (1000, "ہزار"), (100, "سو")):
        if n >= size:
            parts.append(number_words(n // size) + " " + word)
            n %= size
    if n:
        parts.append(_ONES[n])
    return " ".join(parts)


def _decimal(m: re.Match) -> str:
    whole, frac = m.group(1), m.group(2)
    return number_words(int(whole)) + " اعشاریہ " + " ".join(_DIGIT[int(d)] for d in frac)


def _numbers(text: str) -> str:
    text = re.sub(r"(\d+)\+", r"\1 پلس", text)                       # urine ketones 2+
    text = re.sub(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)", r"\1 سے \2", text)  # 3-4, 24-48
    text = re.sub(r"(\d+)\.(\d+)", _decimal, text)                   # 8.1, 3.0
    text = re.sub(r"\d+", lambda m: number_words(int(m.group(0))), text)
    return text


def _lines_to_sentences(text: str) -> str:
    """Markdown and line breaks -> punctuation the voice pauses on."""
    out = []
    for raw in text.split("\n"):
        line = raw.strip().replace("*", "").replace("_", " ")
        if line.startswith("- "):
            line = line[2:].strip()
        if not line:
            continue
        if re.search(r"(،|\bیا|\bاور)$", line):
            line = line.rstrip("،") + "،"
        elif not re.search(r"[۔؟!:]$", line):
            line += "۔"
        out.append(line)
    return " ".join(out)


def to_speech(script: str) -> str:
    """The exact words to synthesise. Raises ValueError if anything unpronounceable is left."""
    text = script.translate(_URDU_DIGITS)
    for pat, rep in _TERMS:
        text = re.sub(pat, rep, text)
    text = _lines_to_sentences(text)
    text = _numbers(text)
    text = re.sub(r"\s*[()]\s*", "، ", text)
    text = text.replace("/", " یا ").replace("?", "؟").replace(",", "،").replace(";", "،")
    text = re.sub(r"\.(?=\s|$)", "۔", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([،۔؟!:])", r"\1", text)
    text = re.sub(r"،(\s*[،۔؟!:])+", lambda m: m.group(0)[-1], text)  # "، ۔" -> "۔"
    text = re.sub(r"([۔؟!:])\s*،", r"\1", text)
    text = text.strip(" ،")
    left = _LEFTOVER.findall(text)
    if left:
        raise ValueError(f"unpronounceable characters left in Urdu speech: {''.join(sorted(set(left)))!r} "
                         f"in {text!r}")
    return text


def segments(spoken: str) -> List[str]:
    """Split spoken text into sentence-sized pieces (each ends with its punctuation)."""
    parts = re.findall(r"[^۔؟!:]+[۔؟!:]?", spoken)
    return [p.strip() for p in parts if p.strip(" ،")]


def pause_after(segment: str) -> int:
    """Milliseconds of silence after a segment."""
    return 220 if segment.endswith(":") else 380
