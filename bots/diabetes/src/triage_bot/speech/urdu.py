"""Urdu spoken scripts for every patient-facing message (accessibility audio only).

This module mirrors responses/templates.py name for name: the same constants,
the same functions taking the same PatientState, and CARDS with the same keys,
ranks and escalation ranks. The renderer composes English and Urdu from the
same structure (renderer._compose), so a voice note always says the same thing
as the text it follows. Nothing here is read by the rule engine; it cannot
change a question, a rule or a decision.

How the scripts are written
  - faithful to the approved English wording: no advice added or removed
  - conversational Pakistani Urdu, read aloud ("شوگر" for diabetes / blood
    sugar, "ڈاکٹر کو دکھائیں" for "see a doctor")
  - first person is masculine ("پوچھوں گا") to match the male Piper voice
    ur_PK-fasih-medium; change these verbs if a female voice is used
  - numbers are written as digits and units / abbreviations in their usual
    Latin form (70 mg/dL, OPD, BHU, HbA1c, Rescue 1122); speech/normalize.py
    turns them into Urdu words before synthesis, so the pronunciation of
    every number and term is decided in one place and tested
  - no markdown emphasis is needed; list lines start with "- " and end
    without punctuation, the normaliser adds the pauses

Status: translation by the development team. Must be reviewed by a native
Urdu-speaking clinician before patient use (open item I-16 in
docs/CLINICAL_RULES.md).
"""

from typing import Dict, List, Optional

from ..responses.templates import Card
from ..state.models import PatientState, Tri

# --- conversation ------------------------------------------------------------------

INTRO = (
    "السلام علیکم! میں شالامار ڈائبیٹیز ہیلپر ہوں۔",
    "میں آپ سے چند مختصر سوال پوچھوں گا۔ زیادہ تر آپ کو صرف جواب پر ٹیپ کرنا ہے۔ پھر میں بتاؤں گا کہ ابھی "
    "کیا کرنا ہے، اور علاج کہاں سے لینا ہے: گھر پر، کلینک میں، یا ایمرجنسی میں۔\n\nاگر آپ کسی اور کی طرف سے "
    "پیغام بھیج رہے ہیں، تو ان کی طرف سے جواب دیں۔",
    "اگر کوئی بے ہوش ہو گیا ہے، اسے دورہ پڑ رہا ہے، وہ جاگ نہیں رہا، یا نگل نہیں سکتا، تو ابھی Rescue 1122 "
    "پر کال کریں، میرا انتظار نہ کریں۔\n\nمیں بیماری کی تشخیص نہیں کر سکتا، اور دوا کی مقدار کے بارے میں "
    "مشورہ نہیں دے سکتا۔",
)

SCOPE_MEDICINES = ("معذرت، میں دوا کی مقدار کے بارے میں مدد نہیں کر سکتا۔ میں انسولین یا شوگر کی کسی اور دوا کی "
                   "مقدار کا حساب نہیں لگا سکتا، اسے بدلنے کا نہیں کہہ سکتا، کوئی دوا شروع یا بند کرنے کا نہیں "
                   "کہہ سکتا، اور انسولین اور کاربوہائیڈریٹ کا تناسب نہیں بتا سکتا۔\n\nدوا کی مقدار میں تبدیلی کے "
                   "بارے میں اپنے ڈاکٹر سے بات کریں۔ اور بیماری کے دوران اپنی انسولین بند نہ کریں، اس کی مقدار "
                   "کے لیے اپنے ڈاکٹر سے رابطہ کریں۔\n\nمیں پھر بھی یہ طے کرنے میں آپ کی مدد کر سکتا ہوں کہ آپ "
                   "کی ابھی کی حالت میں کیا کرنا ہے اور علاج کہاں سے لینا ہے۔")

CLARIFY_PREFIX = "کوئی بات نہیں، اس سوال کا جواب دینا کبھی کبھی مشکل ہوتا ہے۔"
RESTARTED = "کوئی بات نہیں، چلیں دوبارہ شروع کرتے ہیں۔"
UPDATED_PREFIX = "بتانے کا شکریہ۔ اس سے میرا مشورہ بدل گیا ہے:"
MORE_INFO_PREFIX = "بتانے کا شکریہ۔ مجھے ایک بات اور دیکھنے دیں۔"
UNCHANGED = "شکریہ۔ میرا مشورہ وہی ہے جو اوپر دیا ہے۔ اگر کچھ بدلے تو مجھے دوبارہ پیغام کریں۔"
UNCERTAIN_PREFIX = "کچھ جواب واضح نہیں تھے، اس لیے احتیاط کے طور پر میں آپ کو زیادہ فوری والا مشورہ دے رہا ہوں۔"
CLOSING = ("اگر کچھ بدلے یا کوئی نئی علامت نظر آئے، تو مجھے دوبارہ پیغام کریں۔\nنیا چیک شروع کرنے کے لیے restart "
           "لکھ کر بھیجیں۔")

MULTI_HINT = "جو جو لاگو ہوں، سب چنیں۔"
CHOOSE_BELOW = "براہ کرم دیے گئے جوابات میں سے ایک چنیں۔"
GLUCOSE_OPTIONS_HINT = "اگر میٹر پر HI یا LO لکھا ہو، یا آپ ابھی چیک نہیں کر سکتے، تو وہی بتا دیں۔"


def option_line(number: int, label: str) -> str:
    """One spoken answer option, numbered like the WhatsApp text ("reply with the number")."""
    return f"نمبر {number}: {label}۔"


# --- readings ----------------------------------------------------------------------

READING_NONE = "کوئی بات نہیں، پھر میں علامات کے مطابق مشورہ دوں گا۔"
READING_UNIT_UNKNOWN = ("کوئی بات نہیں۔ چونکہ یونٹ کا یقین نہیں ہے، اس لیے میں یہ نمبر استعمال نہیں کروں گا، بلکہ "
                        "علامات کے مطابق مشورہ دوں گا۔")
READING_UNREADABLE_GAVE_UP = "میں اب بھی اسے میٹر کی ریڈنگ کے طور پر نہیں پڑھ سکا، اس لیے میں علامات کے مطابق مشورہ دوں گا۔"


def _display(g) -> str:
    if g.kind in ("HI", "LO"):
        return g.kind
    if g.unit == "mmol/L":
        return f"{g.entered_value:g} mmol/L، یعنی تقریباً {round(g.mg_dl)} mg/dL"
    return f"{round(g.mg_dl)} mg/dL"


def reading_ack(state: PatientState) -> Optional[str]:
    g = state.glucose
    if g is None:
        return None
    if g.kind == "HI":
        return "شکریہ۔ میٹر پر HI لکھا ہے، یعنی شوگر اتنی زیادہ ہے کہ میٹر اسے ناپ نہیں سکتا۔"
    if g.kind == "LO":
        return "شکریہ۔ میٹر پر LO لکھا ہے، یعنی شوگر اتنی کم ہے کہ میٹر اسے ناپ نہیں سکتا۔"
    text = f"شکریہ، میں نے {_display(g)} نوٹ کر لیا ہے۔"
    if g.out_of_meter_range:
        side = "بہت زیادہ" if g.mg_dl >= 400 else "بہت کم"
        text += f" یہ عام طور پر گھریلو میٹر کی حد سے باہر ہے، اس لیے میں اسے {side} سمجھوں گا۔"
    return text


# --- emergency -----------------------------------------------------------------------

EMERGENCY_HEAD = "ابھی Rescue 1122 پر کال کریں، یا فوراً قریبی ایمرجنسی جائیں۔"
EMERGENCY_WHERE = "شالامار ہسپتال کی ایمرجنسی میں جائیں، یا قریب ترین ایمرجنسی میں۔"
WHILE_WAITING = ("مدد آنے تک:\n"
                 "- جو شخص غنودگی میں ہو، بے ہوش ہو، یا جسے دورہ پڑ رہا ہو، اس کے منہ میں کھانا، پانی یا چینی نہ ڈالیں\n"
                 "- انہیں کروٹ کے بل لٹا دیں، یعنی ریکوری پوزیشن میں\n"
                 "- ان کے پاس رہیں")

EMERGENCY_FRAMING = {
    "G1": "آپ نے جو بتایا ہے، اس کے لیے ابھی ایمرجنسی علاج کی ضرورت ہے۔",
    "A3": "یہ علامات سنگین ہو سکتی ہیں، اور انہیں ابھی ایمرجنسی علاج کی ضرورت ہے۔",
    "B2": "یہ علامات سنگین ہو سکتی ہیں، اور انہیں ابھی ایمرجنسی علاج کی ضرورت ہے۔",
    "C2": ("یہ علامات سنگین ہو سکتی ہیں اور ابھی قدم اٹھانے کی ضرورت ہے۔ ہو سکتا ہے یہ صرف شوگر کی شروعات نہیں، "
           "بلکہ پہلے ہی شوگر کی ایمرجنسی ہو۔"),
    "D3": "پاؤں کی ان تبدیلیوں کے لیے فوراً ہسپتال میں علاج کی ضرورت ہے۔",
    "D2-ESC": "آپ نے پاؤں کی جو نشانیاں بتائی ہیں، ان کے لیے فوراً ہسپتال میں علاج کی ضرورت ہے۔",
}

GLUCAGON_YES = ("چونکہ آپ کے گھر میں گلوکاگون موجود ہے: اگر آپ کو اس کا استعمال سکھایا گیا ہے، تو مدد کا انتظار "
                "کرتے ہوئے اسے ویسے ہی استعمال کر سکتے ہیں جیسے سکھایا گیا تھا۔ اس کی وجہ سے Rescue 1122 کو کال "
                "کرنے میں دیر نہ کریں۔")
GLUCAGON_NO = ("ٹھیک ہے۔ ابھی Rescue 1122 پر کال کریں یا قریبی ایمرجنسی جائیں، اور انتظار کے دوران اوپر دیے گئے "
               "قدموں پر عمل کریں۔")


def emergency_text(primary: str, triggered: List[str]) -> str:
    parts = [EMERGENCY_HEAD, EMERGENCY_FRAMING.get(primary, EMERGENCY_FRAMING["G1"]), EMERGENCY_WHERE]
    if {"G1", "A3"} & (set(triggered) | {primary}):
        parts.append(WHILE_WAITING)
    return "\n\n".join(parts)


# --- destinations ----------------------------------------------------------------------

CLINIC_SHORT = "شوگر کلینک یا میڈیکل OPD"
CLINIC = CLINIC_SHORT + "، جیسے سائیڈر یا شالامار، یا قریب ترین میڈیکل OPD"
FOOT_CLINIC = ("ڈائبیٹک فٹ کلینک، یا کسی ایسے ہسپتال کی OPD جہاں سرجری کی سہولت ہو، جیسے سائیڈر یا شالامار، یا "
               "قریب ترین ہسپتال")
GO_TO = "یہاں جائیں: "  # spoken Urdu puts the place after the verb: "go here: <place>"
NOT_BHU = "BHU میں نہیں"
URGENT_WHEN = "ہو سکے تو آج ہی، اور زیادہ سے زیادہ 48 گھنٹوں کے اندر"


def _has_reading(state: PatientState) -> bool:
    return state.get("glucose_reading_available") == Tri.TRUE


def _is(state: PatientState, var: str) -> bool:
    return state.get(var) == Tri.TRUE


def hypo_steps(state: PatientState) -> str:
    sugar = ("پہلا قدم: ابھی 15 گرام جلد اثر کرنے والی چینی لیں:\n"
             "- آدھے گلاس پانی میں 3-4 چائے کے چمچ چینی گھول کر، یا\n"
             "- تقریباً 150 ml، یعنی آدھا گلاس، عام جوس یا عام کولڈ ڈرنک، ڈائٹ والی نہیں\n"
             "اس پہلے علاج کے لیے چاکلیٹ، بسکٹ یا چکنائی والی چیزیں نہ لیں۔\n")
    if _has_reading(state):
        return sugar + ("دوسرا قدم: 15 منٹ بعد دوبارہ شوگر چیک کریں۔\n"
                        "تیسرا قدم: اگر شوگر اب بھی کم ہو، یعنی 70 mg/dL سے کم، تو پہلا قدم دہرائیں، کل ملا کر 3 "
                        "بار تک۔\n"
                        "چوتھا قدم: جب شوگر 70 mg/dL سے اوپر آ جائے، اور اگلا کھانا ایک گھنٹے سے زیادہ دور ہو، "
                        "تو کچھ ہلکا پھلکا یا کھانا کھا لیں۔")
    return sugar + ("دوسرا قدم: 15 منٹ بعد دوبارہ دیکھیں کہ کیسا محسوس ہو رہا ہے، یا اگر میٹر مل جائے تو شوگر "
                    "چیک کریں۔\n"
                    "تیسرا قدم: اگر شوگر اب بھی کم لگے، یعنی علامات ٹھیک نہ ہوں، یا شوگر 70 mg/dL سے کم ہو، تو "
                    "پہلا قدم دہرائیں، کل ملا کر 3 بار تک۔\n"
                    "چوتھا قدم: جب طبیعت بہتر ہو جائے، یا شوگر 70 mg/dL سے اوپر آ جائے، اور اگلا کھانا ایک "
                    "گھنٹے سے زیادہ دور ہو، تو کچھ ہلکا پھلکا یا کھانا کھا لیں۔")


def _hypo_reading_line(state: PatientState) -> str:
    g = state.glucose
    if g is None:
        return ""
    if g.kind == "LO":
        return "میٹر پر LO لکھا ہے، یعنی شوگر اتنی کم ہے کہ میٹر ناپ نہیں سکتا۔"
    if g.comparable() < 54:
        return "آپ کی ریڈنگ 54 mg/dL سے کم ہے۔"
    if g.comparable() < 70:
        return "آپ کی ریڈنگ 70 mg/dL سے کم ہے۔"
    return ""


def _hypo_lead(state: PatientState) -> str:
    line = _hypo_reading_line(state)
    if line:
        return line
    return ("آپ نے جو کچھ علامات چنی ہیں، جیسے کانپنا، پسینہ آنا، بہت بھوک لگنا، یا الجھن، وہ شوگر کم ہونے کی "
            "نشانی ہو سکتی ہیں۔ میٹر کی ریڈنگ نہ ہو، تو مشورہ یہ ہے کہ اسے کم شوگر سمجھ کر علاج کریں۔")


STEPS_ALREADY_SENT = ("کم شوگر کے جو قدم میں نے اوپر بھیجے ہیں، ان پر عمل جاری رکھیں: 15 گرام جلد اثر کرنے والی "
                      "چینی، 15 منٹ بعد دوبارہ چیک، 3 بار تک دہرائیں، پھر اگر اگلا کھانا ایک گھنٹے سے زیادہ دور ہو "
                      "تو کچھ ہلکا پھلکا یا کھانا۔")


def interim_hypo(state: PatientState) -> str:
    return "\n\n".join(["جب تک ہم سوال مکمل کریں، ابھی کم شوگر کا علاج کریں۔", _hypo_lead(state), hypo_steps(state)])


def _hypo_history_reasons(state: PatientState) -> List[str]:
    r = []
    if _is(state, "hypos_2plus_this_week"):
        r.append("پچھلے ایک ہفتے میں 2 یا زیادہ بار شوگر کم ہوئی ہے")
    elif _is(state, "recurrent_hypos"):
        r.append("شوگر بار بار کم ہو رہی ہے")
    if _is(state, "severe_past_hypo"):
        r.append("پہلے کبھی شوگر بہت زیادہ کم ہو چکی ہے")
    if _is(state, "night_hypos"):
        r.append("رات کو شوگر کم ہوتی ہے")
    if _is(state, "does_not_notice_hypos"):
        r.append("کم شوگر کی علامات ہمیشہ محسوس نہیں ہوتیں")
    g = state.glucose
    if (g is not None and g.comparable() < 54) or _is(state, "recent_reading_below_54"):
        r.append("کوئی ریڈنگ 54 mg/dL سے کم آئی ہے")
    return r


def _tell_the_doctor(state: PatientState) -> str:
    meds = [label for var, label in (("takes_insulin", "انسولین"),
                                     ("takes_sulfonylurea", "گلائبین کلامائیڈ یا گلیمیپرائیڈ"),
                                     ("takes_sglt2", "ڈاپاگلیفلوزن یا ایمپاگلیفلوزن"),
                                     ("takes_other_diabetes_medicine", "شوگر کی دوسری گولیاں"))
            if _is(state, var)]
    items = []
    if meds:
        items.append("آپ کون سی دوائیں لیتے ہیں (" + "، ".join(meds) + ")")
    if _is(state, "missed_meal"):
        items.append("یہ کہ کھانا چھوٹ گیا یا دیر سے کھایا گیا")
    return ("ڈاکٹر کو دکھائیں تو انہیں بتائیں: " + _join(items) + "۔") if items else ""


def _reading_line(state: PatientState) -> str:
    g = state.glucose
    if g is None:
        return ""
    if g.kind == "HI":
        return "آپ کے میٹر پر HI لکھا ہے، یعنی شوگر اتنی زیادہ ہے کہ میٹر ناپ نہیں سکتا۔"
    if g.kind == "LO":
        return "آپ کے میٹر پر LO لکھا ہے، یعنی شوگر اتنی کم ہے کہ میٹر ناپ نہیں سکتا۔"
    return f"آپ کی ریڈنگ: {_display(g)}۔"


_SYMPTOM_WORDS = (("thirst", "بہت پیاس"), ("frequent_urination", "بار بار پیشاب آنا"),
                  ("fatigue", "بہت تھکاوٹ"), ("blurred_vision", "دھندلا نظر آنا"))


def _hyper_symptoms(state: PatientState) -> str:
    return _join([w for v, w in _SYMPTOM_WORDS if _is(state, v)])


NO_PAIN_WARNING = ("اگر درد نہیں ہو رہا تو اس سے مطمئن نہ ہوں۔ شوگر کی وجہ سے نسوں کو نقصان پہنچنے سے پاؤں کا مسئلہ "
                   "تقریباً بغیر درد کے ہو سکتا ہے۔")
FOOT_CARE = ("پاؤں کی روزانہ دیکھ بھال:\n"
             "- ہر روز اپنے پاؤں چیک کریں، آئینے کی مدد سے، یا گھر کے کسی فرد سے کہہ کر\n"
             "- انگلیوں کے درمیان دھو کر خشک کریں۔ پاؤں پر موئسچرائزر لگائیں، لیکن انگلیوں کے درمیان نہیں\n"
             "- گھر کے اندر یا باہر ننگے پاؤں نہ چلیں۔ جوتا پہننے سے پہلے اس کے اندر دیکھ لیں\n"
             "- پاؤں کی سخت گٹھلیاں یعنی کارن خود نہ کاٹیں، اور پاؤں پر گرم پانی کی بوتل یا ہیٹر استعمال نہ کریں")
C_NO_RELATIVE_MEDS = "براہ کرم کسی رشتہ دار کی شوگر کی دوائیں شروع نہ کریں۔"
C_TEST_WHERE = "کسی BHU، لیبارٹری یا کلینک سے خالی پیٹ شوگر کا ٹیسٹ، یا HbA1c ٹیسٹ کروائیں۔"
A2_WHERE = ("سائیڈر یا شالامار، یا قریب ترین میڈیکل OPD جائیں۔ BHU نہیں، کیونکہ BHU کا عملہ انسولین یا سلفونائل "
            "یوریا گولیوں، یعنی گلائبین کلامائیڈ اور گلیمیپرائیڈ، میں تبدیلی نہیں کر سکتا۔ یہ ایمرجنسی نہیں ہے۔")
CLINIC_NOT_BHU = "BHU کے بجائے " + GO_TO + CLINIC + "۔"
FOOT_SAME_DAY_IF = (1, "پاؤں میں سرخی، سوجن، گرمی، رطوبت یا پیپ، یا بدبو آ جائے، تو اسی دن چیک کروائیں۔ " + GO_TO
                    + FOOT_CLINIC + "۔ " + NOT_BHU)
HYPO_URGENT_IF = (2, "3 بار علاج کے بعد بھی شوگر 70 mg/dL سے کم رہے، یا علامات بگڑیں، تو فوری ڈاکٹر کو دکھائیں، "
                     + URGENT_WHEN + "، " + CLINIC_SHORT + " میں")


def _a1u_reason(state: PatientState) -> str:
    reasons = []
    g = state.glucose
    if g is not None and g.comparable() < 54:
        reasons.append("ریڈنگ 54 mg/dL سے کم ہے" if g.kind != "LO" else "میٹر پر LO لکھا ہے")
    if _is(state, "hypo_treated_3x_still_low"):
        reasons.append("3 بار علاج کے بعد بھی شوگر کم ہے")
    if _is(state, "hypo_symptoms_worsening"):
        reasons.append("علامات بگڑ رہی ہیں")
    return ("چونکہ " + _join(reasons) + "، اس لیے ڈاکٹر کو یہ دیکھنا ضروری ہے۔") if reasons else \
        "ڈاکٹر کو یہ دیکھنا ضروری ہے۔"


def _a2_reason(state: PatientState) -> str:
    r = _hypo_history_reasons(state)
    return ("چونکہ " + _join(r) + "، اس لیے آپ کے شوگر کے علاج کا جائزہ لینا چاہیے۔") if r else \
        "آپ کے شوگر کے علاج کا جائزہ لینا چاہیے۔"


def _c1u_reason(state: PatientState) -> str:
    reasons = []
    if _is(state, "weight_loss") and (_is(state, "thirst") or _is(state, "frequent_urination")):
        reasons.append("پیاس یا بار بار پیشاب کے ساتھ واضح طور پر وزن کم ہونا")
    if state.glucose is not None and state.glucose.comparable() >= 300:
        reasons.append(("HI" if state.glucose.kind == "HI" else _display(state.glucose))
                       + " کی ریڈنگ، جو 300 mg/dL یا اس سے زیادہ ہے")
    return ("آپ نے بتایا ہے: " + _join(reasons) + "۔") if reasons else ""


def _hypo_actions(state: PatientState, steps_sent: bool) -> List[str]:
    if _is(state, "hypo_treated_3x_still_low"):
        return []
    if steps_sent:
        return [STEPS_ALREADY_SENT]
    return ["ابھی کم شوگر کا علاج کریں۔\n\n" + _hypo_lead(state) + "\n\n" + hypo_steps(state)]


def _reading_of(s: PatientState) -> str:
    return _display(s.glucose) if s.glucose else ""


_TELL = lambda s, sent: [x for x in [_tell_the_doctor(s)] if x]  # noqa: E731
_FOOT_WHERE = lambda s: GO_TO + FOOT_CLINIC + "۔ " + NOT_BHU + "۔"  # noqa: E731

CARDS: Dict[str, Card] = {
    "A1": Card("آپ اس کا خیال گھر پر رکھ سکتے ہیں۔", 9,
               actions=_hypo_actions, escalations=(HYPO_URGENT_IF,)),
    "A1-U": Card("فوری ڈاکٹر کو دکھائیں، " + URGENT_WHEN + "۔", 2,
                 where=lambda s: GO_TO + CLINIC + "۔", reason=_a1u_reason,
                 also=lambda s: "کم شوگر کا یہ واقعہ، ڈاکٹر کو اس کا جائزہ لینا چاہیے",
                 actions=_hypo_actions),
    "A2": Card("علاج کے جائزے کے لیے ایک ہفتے کے اندر ڈاکٹر کو دکھائیں۔", 5,
               where=lambda s: A2_WHERE, reason=_a2_reason,
               also=lambda s: "شوگر کم ہونے کے واقعات، اور اپنے شوگر کے علاج کا جائزہ لینے کا کہیں",
               actions=_TELL),
    "A2-48H": Card("علاج کے جائزے کے لیے 24 سے 48 گھنٹوں کے اندر ڈاکٹر کو دکھائیں۔", 3,
                   where=lambda s: A2_WHERE, reason=_a2_reason,
                   also=lambda s: "شوگر کم ہونے کے واقعات، اور اپنے شوگر کے علاج کا جائزہ لینے کا کہیں",
                   actions=_TELL),
    "B1": Card("ایک ہفتے کے اندر ڈاکٹر کو دکھائیں۔", 5,
               where=lambda s: CLINIC_NOT_BHU,
               reason=lambda s: ("آپ نے بتایا: " + _hyper_symptoms(s) + "۔ ان علامات کا معائنہ ہونا چاہیے۔")
               if _hyper_symptoms(s) else "ان علامات کا معائنہ ہونا چاہیے۔",
               also=lambda s: "زیادہ شوگر کی علامات (" + (_hyper_symptoms(s) or "جو آپ نے بتائیں") + ")"),
    "B3-ROUTINE": Card("ایک ہفتے کے اندر ڈاکٹر کو دکھائیں۔", 5, where=lambda s: CLINIC_NOT_BHU,
                       reason=lambda s: _reading_line(s) + " ریڈنگ 250 سے 300 mg/dL کے درمیان ہو، تو ڈاکٹر کو ایک "
                                                           "ہفتے کے اندر دیکھنا چاہیے۔",
                       also=lambda s: "آپ کی شوگر کی ریڈنگ (" + _reading_of(s) + ")"),
    "B3-24H": Card("24 گھنٹوں کے اندر ڈاکٹر کو دکھائیں۔", 2, where=lambda s: CLINIC_NOT_BHU,
                   reason=lambda s: _reading_line(s) + " ریڈنگ 300 mg/dL سے اوپر ہو، تو ڈاکٹر کو 24 گھنٹوں کے اندر "
                                                       "دیکھنا چاہیے۔",
                   also=lambda s: "آپ کی شوگر کی ریڈنگ (" + _reading_of(s) + ")"),
    "B3-SAMEDAY": Card("آج ہی ڈاکٹر کو دکھائیں۔", 1, where=lambda s: CLINIC_NOT_BHU,
                       reason=lambda s: _reading_line(s) + " ریڈنگ 400 mg/dL یا اس سے زیادہ ہو، یا میٹر پر HI ہو، تو "
                                                           "ڈاکٹر کو اسی دن دیکھنا چاہیے۔",
                       also=lambda s: "آپ کی شوگر کی ریڈنگ (" + ("HI" if s.glucose and s.glucose.kind == "HI"
                                                                 else _reading_of(s)) + ")"),
    "C1": Card("ایک ہفتے کے اندر شوگر کا ٹیسٹ کروائیں۔", 5,
               where=lambda s: C_TEST_WHERE + " یہ ایمرجنسی نہیں ہے۔",
               reason=lambda s: "ان علامات کی جانچ کے لیے شوگر کا ٹیسٹ ہونا چاہیے۔",
               also=lambda s: "شوگر کا ٹیسٹ، یعنی خالی پیٹ شوگر یا HbA1c",
               actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "C1-FEWDAYS": Card("اگلے چند دنوں میں شوگر کا ٹیسٹ کروائیں۔", 4,
                       where=lambda s: C_TEST_WHERE + " یہ ایمرجنسی نہیں ہے۔",
                       reason=lambda s: _reading_line(s) + " ریڈنگ 200 سے 299 mg/dL ہو، تو چند دنوں کے اندر ٹیسٹ "
                                                           "ضروری ہے۔",
                       also=lambda s: "شوگر کا ٹیسٹ، یعنی خالی پیٹ شوگر یا HbA1c",
                       actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "C1-U": Card("24 گھنٹوں کے اندر شوگر کا ٹیسٹ کروائیں۔", 2,
                 where=lambda s: C_TEST_WHERE + " یہ ایمرجنسی نہیں ہے، لیکن براہ کرم دیر نہ کریں۔",
                 reason=_c1u_reason,
                 also=lambda s: "شوگر کا ٹیسٹ، یعنی خالی پیٹ شوگر یا HbA1c",
                 actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "D1": Card("آپ گھر پر اس کا خیال رکھ سکتے ہیں۔", 9,
               actions=lambda s, sent: [FOOT_CARE + "\n\n" + NO_PAIN_WARNING],
               escalations=((3, "پاؤں پر کوئی زخم، چھالا، کٹ، یا خون آئے، تو 24 سے 48 گھنٹوں کے اندر پاؤں کی "
                                "دیکھ بھال کے کسی تربیت یافتہ ماہر سے چیک کروائیں"), FOOT_SAME_DAY_IF)),
    "D4": Card("24 سے 48 گھنٹوں کے اندر پاؤں کی دیکھ بھال کے کسی تربیت یافتہ ماہر سے پاؤں چیک کروائیں۔", 3,
               where=lambda s: "مثال کے طور پر ڈائبیٹک فٹ کلینک میں۔",
               reason=lambda s: "پاؤں کی جلد کہیں سے بھی پھٹی ہو، تو ماہر کا معائنہ ضروری ہے، چاہے وہ ٹھیک ہی کیوں "
                                "نہ لگے۔",
               also=lambda s: "آپ کے پاؤں کی پھٹی ہوئی جلد، بہتر ہے کسی تربیت یافتہ ماہر سے",
               actions=lambda s, sent: [NO_PAIN_WARNING], escalations=(FOOT_SAME_DAY_IF,)),
    "D2-48H": Card("48 گھنٹوں کے اندر زخم چیک کروائیں۔", 3,
                   where=_FOOT_WHERE,
                   reason=lambda s: "جو زخم 2 ہفتے بعد بھی ٹھیک نہیں ہوا، اس کا ماہر سے معائنہ ضروری ہے۔",
                   also=lambda s: "وہ زخم جو ٹھیک نہیں ہوا، ڈائبیٹک فٹ کلینک میں، یا سرجری کی سہولت والی ہسپتال "
                                  "OPD میں",
                   actions=lambda s, sent: [NO_PAIN_WARNING], escalations=(FOOT_SAME_DAY_IF,)),
    "D2-SAMEDAY": Card("آج ہی پاؤں چیک کروائیں۔", 1,
                       where=_FOOT_WHERE,
                       reason=lambda s: "شوگر کے مریض کے پاؤں میں سرخی، سوجن، گرمی، رطوبت، یا بدبو چند دنوں میں "
                                        "سنگین ہو سکتی ہے، اور ہو سکتا ہے زخم کی صفائی، ایکسرے، یا اینٹی بائیوٹک کے "
                                        "بارے میں فیصلے کرنے پڑیں۔",
                       also=lambda s: "پاؤں (سرخی، سوجن، گرمی، رطوبت، یا بدبو)، ڈائبیٹک فٹ کلینک میں، یا سرجری "
                                      "کی سہولت والی ہسپتال OPD میں"),
}

ALSO_HEAD = "اسی وزٹ میں یہ بھی چیک کروائیں:"
SOONER_HEAD = "اگر حالت بدلے، تو جلدی مدد لیں:"


def sooner_line(item: str) -> str:
    return "- اگر " + item


NET_HEAD = "ان میں سے کچھ بھی ہو، تو فوراً Rescue 1122 پر کال کریں یا قریبی ایمرجنسی جائیں:"
NET = {
    "A": ("مریض جاگ نہ رہا ہو، دورہ پڑے، نگل نہ سکے، یا بہت غنودگی میں ہو۔ ایسی صورت میں اس کے منہ میں کھانا، "
          "پانی، یا چینی نہ ڈالیں"),
    "B": "الٹی ہو، غنودگی ہو، سانس تیز یا گہری ہو، یا کچھ پی نہ سکے",
    "C": "حالت تیزی سے بگڑے، یا الٹی، دست، پیٹ میں درد، غنودگی یا الجھن ہو، یا سانس تیز یا گہری ہو",
    "D": ("پاؤں کی سرخی پھیلے، یعنی زخم سے 2 cm سے زیادہ، یا پاؤں کے اوپر کی طرف، بخار یا کپکپی ہو، انگلیاں یا "
          "جلد کالی یا نیلی ہو جائے، یا پاؤں اچانک ٹھنڈا، پیلا یا نیلا ہو جائے اور درد ہو، یا سُن پاؤں میں نیا "
          "شدید درد ہو"),
    "D2": "پاؤں کی ان علامات کے ساتھ جلد کے نیچے چرچراہٹ محسوس ہو، طبیعت عمومی طور پر خراب لگے، یا شوگر اچانک "
          "بہت بڑھ جائے",
}


def safety_net(keys: List[str]) -> str:
    return NET_HEAD + "\n" + "\n".join("- " + NET[k] for k in keys)


NO_MATCHING_RULE = ("شکریہ۔ آپ نے جو بتایا ہے، اس میں مجھے ابھی وہ خطرے کی کوئی علامت نظر نہیں آئی جو میں چیک "
                    "کرتا ہوں۔\n\nاگر طبیعت خراب ہو، یا آپ پریشان ہوں، تو اپنے ڈاکٹر، شوگر کلینک، یا BHU سے "
                    "رابطہ کریں۔\n\nاگر کوئی بے ہوش ہو جائے، دورہ پڑے، جاگ نہ سکے، بہت غنودگی میں ہو، یا نگل نہ سکے، "
                    "تو Rescue 1122 پر کال کریں یا قریبی ایمرجنسی جائیں۔")

_WORSE = "اگر حالت بگڑے، تو Rescue 1122 پر کال کریں یا قریبی ایمرجنسی جائیں۔"
SAFE_FALLBACK = {
    4: EMERGENCY_HEAD + "\n\nیہ علامات سنگین ہو سکتی ہیں اور قدم اٹھانے کی ضرورت ہے۔ " + EMERGENCY_WHERE,
    3: ("یہ علامات سنگین ہو سکتی ہیں اور قدم اٹھانے کی ضرورت ہے۔ براہ کرم ڈاکٹر کو دکھائیں، " + URGENT_WHEN + "۔ "
        + GO_TO + CLINIC + "۔ " + _WORSE),
    2: "براہ کرم ایک ہفتے کے اندر ڈاکٹر کو دکھائیں۔ " + GO_TO + CLINIC + "۔ " + _WORSE,
    1: ("اپنی طبیعت پر نظر رکھیں۔ اگر بہتری نہ ہو، تو اپنے ڈاکٹر یا BHU سے رابطہ کریں۔ " + _WORSE),
    0: ("معذرت، میں یہ پیغام نہیں دکھا سکتا۔ اگر طبیعت خراب ہے یا آپ پریشان ہیں، تو اپنے ڈاکٹر یا BHU سے رابطہ "
        "کریں، اور اگر معاملہ فوری ہو تو Rescue 1122 پر کال کریں یا قریبی ایمرجنسی جائیں۔"),
}


def _join(items: List[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return "، ".join(items[:-1]) + " اور " + items[-1]


# --- questions ------------------------------------------------------------------------
# qid -> {"text", "clarify", "lead_in", "options": {option id: label}}

_YES, _NO, _NOT_SURE = "ہاں", "نہیں", "مجھے یقین نہیں"
_NONE, _OTHER = "ان میں سے کچھ نہیں", "کچھ اور، اپنا جواب لکھیں"
_YNO = {"yes": _YES, "no": _NO, "not_sure": _NOT_SURE, "other": _OTHER}

QUESTIONS: Dict[str, dict] = {
    "safety_gate": {
        "text": "پہلے، ایک مختصر حفاظتی سوال۔\n\nجو شخص بیمار ہے، کیا وہ جاگ رہا ہے، آپ کو جواب دے رہا ہے، اور نگل "
                "سکتا ہے؟\n\nاگر آپ خود بیمار ہیں اور یہ پڑھ رہے ہیں، تو ہاں پر ٹیپ کریں۔",
        "clarify": "معذرت، مجھے اس سوال کا پکا جواب چاہیے۔\n\nابھی اس وقت، کیا وہ شخص جاگ رہا ہے، آپ کو جواب دے رہا "
                   "ہے، اور نگل سکتا ہے؟ اگر ان میں سے کوئی بات بھی درست نہیں، تو نہیں پر ٹیپ کریں۔",
        "options": dict(_YNO),
    },
    "safety_events": {
        "text": "اس بیماری کے دوران، کیا ان میں سے کچھ ہوا ہے؟",
        "clarify": "میں دوبارہ پوچھتا ہوں۔\n\nاس بیماری کے دوران، کیا مریض بے ہوش ہوا، اسے دورہ پڑا، یا وہ بہت غنودگی "
                   "میں ہے؟",
        "options": {"unconscious": "بے ہوش ہو گئے، یا آنکھوں کے آگے اندھیرا چھا گیا",
                    "seizure": "دورہ یا جھٹکے پڑے",
                    "very_drowsy": "بہت غنودگی ہے، یا جاگ نہیں پا رہے",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "symptom_screen": {
        "lead_in": "شکریہ۔ اب مجھے بتائیں کہ کیا ہو رہا ہے۔",
        "text": "ان میں سے کون سی علامات آپ کو ابھی ہیں؟ جو جو لاگو ہوں، سب چنیں۔",
        "clarify": "جو علامت ابھی ہے وہ چنیں، یا ان میں سے کچھ نہیں پر ٹیپ کریں۔",
        "options": {"shaking": "کانپنا یا لرزنا", "sweating": "پسینہ آنا", "hunger": "بہت بھوک لگنا",
                    "confused_or_drowsy": "الجھن یا غنودگی", "thirst": "بہت پیاس لگنا",
                    "frequent_urination": "بار بار پیشاب آنا", "fatigue": "بہت تھکاوٹ",
                    "blurred_vision": "دھندلا نظر آنا", "vomiting": "الٹی آنا", "abdominal_pain": "پیٹ میں درد",
                    "breathing_changes": "سانس تیز یا گہری چلنا",
                    "unable_to_drink": "کچھ پی نہیں پا رہے، یا پانی اندر نہیں رکتا",
                    "fruity_breath": "سانس سے پھلوں جیسی یا میٹھی بو آنا",
                    "foot_problem": "پاؤں کا کوئی مسئلہ، جیسے زخم، چھالا، درد، یا جلد میں تبدیلی",
                    "other": "کچھ اور، لکھ کر بتائیں", "none": _NONE},
    },
    "diabetes_status": {
        "text": "کیا کبھی کسی ڈاکٹر نے آپ کو بتایا ہے کہ آپ کو شوگر، یعنی ذیابیطس ہے؟",
        "clarify": "کیا کسی ڈاکٹر نے کبھی شوگر کی تشخیص کی ہے؟ اگر واقعی معلوم نہیں، تو مجھے یقین نہیں چنیں۔",
        "options": dict(_YNO),
    },
    "glucose_unit": {
        "text": "شکریہ۔ آپ کے میٹر پر {pending_value} آیا ہے۔ نمبر کے ساتھ کون سا یونٹ لکھا ہے؟",
        "clarify": "پاکستان میں زیادہ تر میٹر mg/dL دکھاتے ہیں۔ آپ کا میٹر کون سا یونٹ دکھاتا ہے؟",
        "options": {"mg_dl": "mg/dL", "mmol_l": "mmol/L", "not_sure": _NOT_SURE},
    },
    "glucose_access": {
        "lead_in": "اب آپ کی بلڈ شوگر کے بارے میں۔",
        "text": "کیا آپ کے پاس شوگر چیک کرنے کے لیے گلوکومیٹر، یعنی شوگر کا میٹر ہے؟",
        "clarify": "کیا آپ کے پاس شوگر کا ایسا میٹر ہے جو آپ ابھی استعمال کر سکیں؟",
        "options": {"yes": _YES, "no": _NO, "not_sure": _NOT_SURE},
    },
    "glucose_value": {
        "text": "اگر ہو سکے تو ابھی شوگر چیک کریں، یا اپنی سب سے تازہ ریڈنگ بتائیں۔\n\nمیٹر پر جو نمبر آئے، وہ لکھ "
                "کر بھیجیں، مثال کے طور پر 145، یا 8.1 mmol۔",
        "clarify": "معذرت، میں اسے میٹر کی ریڈنگ کے طور پر نہیں پڑھ سکا۔\n\nبراہ کرم صرف میٹر کا نمبر لکھیں، مثال "
                   "کے طور پر 145، یا کوئی جواب چنیں۔",
        "options": {"hi": "میٹر پر HI لکھا ہے", "lo": "میٹر پر LO لکھا ہے",
                    "cannot_check": "میں ابھی چیک نہیں کر سکتا"},
    },
    "diabetes_type": {
        "text": "آپ کو کس قسم کی شوگر ہے؟",
        "options": {"type2": "ٹائپ ٹو", "type1": "ٹائپ ون", "not_sure": "مجھے نہیں معلوم"},
    },
    "medicines": {
        "text": "آپ شوگر کی کون سی دوائیں لیتے ہیں؟ جو جو لاگو ہوں، سب چنیں۔",
        "clarify": "جو دوائیں آپ لیتے ہیں وہ چنیں، اور اگر کوئی نہیں لیتے، تو ان میں سے کچھ نہیں چنیں۔",
        "options": {"takes_insulin": "انسولین", "takes_sulfonylurea": "گلائبین کلامائیڈ یا گلیمیپرائیڈ",
                    "takes_sglt2": "ڈاپاگلیفلوزن یا ایمپاگلیفلوزن",
                    "takes_other_diabetes_medicine": "میٹفارمن، یا کوئی اور گولی",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "ketones": {
        "lead_in": "کیٹونز کے بارے میں ایک مختصر سوال۔",
        "text": "کیا آپ نے آج اپنے کیٹونز چیک کیے ہیں؟",
        "clarify": "اگر آپ نے کیٹونز ٹیسٹ نہیں کیے، تو میں نے چیک نہیں کیے چنیں۔ ورنہ وہ چنیں جو اسٹرپ یا میٹر نے "
                   "دکھایا۔",
        "options": {"urine_high": "پیشاب کی اسٹرپ: 2+ یا اس سے زیادہ",
                    "urine_low": "پیشاب کی اسٹرپ: نیگیٹو، ٹریس، یا 1+",
                    "blood_high": "خون کے کیٹونز: 3.0 یا اس سے زیادہ",
                    "blood_low": "خون کے کیٹونز: 3.0 سے کم",
                    "not_checked": "میں نے چیک نہیں کیے", "not_sure": _NOT_SURE},
    },
    "c_other_symptoms": {
        "text": "کیا آپ نے ان میں سے کچھ محسوس کیا ہے؟",
        "clarify": "کیا بغیر کوشش کے آپ کا وزن کم ہوا ہے، یا آپ کے زخم دیر سے ٹھیک ہوتے ہیں؟",
        "options": {"weight_loss": "بغیر کوشش کے واضح طور پر وزن کم ہو رہا ہے",
                    "slow_healing_sores": "زخم یا کٹ دیر سے ٹھیک ہوتے ہیں",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "c_red_flags": {
        "text": "کیا ان میں سے کچھ ہو رہا ہے؟",
        "clarify": "میں دوبارہ پوچھتا ہوں۔\n\nکیا حالت تیزی سے بگڑ رہی ہے، یا آپ کو دست لگے ہیں؟",
        "options": {"rapid_worsening": "حالت تیزی سے بگڑ رہی ہے", "diarrhoea": "دست",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "foot_red_flags": {
        "lead_in": "آئیں پاؤں کو دیکھتے ہیں۔ ہو سکے تو دوسرے پاؤں سے موازنہ کریں۔",
        "text": "کیا آپ کو ان میں سے کچھ نظر آ رہا ہے؟",
        "clarify": "ایک بار پھر دیکھیں، اور جو نظر آئے وہ چنیں، یا ان میں سے کچھ نہیں چنیں۔",
        "options": {"foot_redness_spreading": "پھیلتی ہوئی سرخی، یعنی زخم سے 2 cm سے زیادہ، یا پاؤں کے اوپر کی طرف",
                    "fever": "بخار یا کپکپی",
                    "foot_colour_change": "دوسرے پاؤں سے رنگ بہت مختلف",
                    "foot_temperature_difference": "دوسرے پاؤں سے بہت زیادہ گرم یا ٹھنڈا",
                    "foot_black_or_blue": "انگلیاں یا جلد کالی یا نیلی",
                    "foot_cold_pale_painful": "اچانک ٹھنڈا، پیلا یا نیلا، اور درد",
                    "foot_new_severe_pain_numb": "جو پاؤں عام طور پر سُن رہتا ہے، اس میں نیا شدید درد",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "foot_infection": {
        "text": "مسئلے والی جگہ پر یا اس کے آس پاس، کیا آپ کو ان میں سے کچھ نظر آتا ہے؟",
        "clarify": "اس جگہ پر یا آس پاس جو نظر آئے وہ چنیں، یا ان میں سے کچھ نہیں چنیں۔",
        "options": {"foot_redness": "سرخی", "foot_swelling": "سوجن", "foot_warmth": "چھونے پر گرم",
                    "foot_discharge": "رطوبت یا پیپ نکل رہی ہے", "foot_odour": "بدبو",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "foot_infection_escalation": {
        "text": "اور کیا ان میں سے کوئی بات درست ہے؟",
        "clarify": "جو بات درست ہو وہ چنیں، یا ان میں سے کچھ نہیں چنیں۔",
        "options": {"foot_crackling": "جلد کے نیچے چرچراہٹ کا احساس",
                    "foot_generally_unwell": "طبیعت عمومی طور پر خراب لگ رہی ہے",
                    "glucose_suddenly_very_high": "شوگر اچانک معمول سے بہت زیادہ",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "foot_skin": {
        "text": "کیا پاؤں کی جلد کہیں سے پھٹی یا کٹی ہوئی ہے؟ جو جو لاگو ہوں، سب چنیں۔",
        "clarify": "کیا پاؤں پر کوئی زخم، چھالا، کٹ، یا خون ہے؟ اگر نہیں، تو نہیں، جلد پھٹی ہوئی نہیں، چنیں۔",
        "options": {"foot_wound": "زخم، کٹ، ناسور، یا السر", "foot_blister": "چھالا",
                    "foot_bleeding_callus": "سخت جلد، یعنی کیلس، جس سے خون آ رہا ہو",
                    "foot_wound_not_healing_2wk": "ایسا زخم جو 2 ہفتے بعد بھی ٹھیک نہیں ہوا",
                    "none": "نہیں، جلد پھٹی ہوئی نہیں۔ مثلاً خشک جلد، بغیر خون والی سخت جلد، یا صرف تکلیف",
                    "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "hypo_escalation": {
        "lead_in": "اس کم شوگر کے بارے میں چند مختصر سوال۔",
        "text": "جب سے یہ شروع ہوا ہے، کیا ان میں سے کچھ ہوا ہے؟",
        "clarify": "میں دوبارہ پوچھتا ہوں۔\n\nکیا آپ 3 بار چینی لے چکے ہیں اور شوگر اب بھی کم ہے، یا علامات بگڑ رہی "
                   "ہیں؟",
        "options": {"hypo_treated_3x_still_low": "3 بار چینی لے چکے ہیں، اور شوگر اب بھی کم ہے",
                    "hypo_symptoms_worsening": "علامات بگڑ رہی ہیں",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "hypo_frequency": {
        "lead_in": "اب عام طور پر شوگر کم ہونے کے بارے میں کچھ پس منظر، صرف آج کا نہیں۔",
        "text": "آج کل شوگر کم ہونے کے واقعات کتنی بار ہو رہے ہیں؟",
        "clarify": "اندازاً، حال ہی میں کتنی بار شوگر کم ہوئی ہے؟",
        "options": {"rare": "یہ کافی عرصے بعد پہلی بار ہوا ہے",
                    "recurrent": "بار بار ہوتا ہے، لیکن ہفتے میں 2 بار سے کم",
                    "2plus_week": "پچھلے ایک ہفتے میں 2 یا زیادہ بار",
                    "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "hypo_history": {
        "text": "کیا کبھی ان میں سے کچھ ہوا ہے؟ جو جو لاگو ہوں، سب چنیں۔",
        "clarify": "جو ہوا ہو وہ چنیں، یا ان میں سے کچھ نہیں چنیں۔",
        "options": {"severe_past_hypo": "شوگر اتنی کم ہوئی کہ کسی اور کو مدد کرنی پڑی",
                    "night_hypos": "رات کو شوگر کم ہونا، یا کم شوگر کی وجہ سے نیند سے جاگنا",
                    "does_not_notice_hypos": "اکثر کم شوگر کی علامات محسوس نہ ہونا",
                    "recent_reading_below_54": "حال ہی میں میٹر پر 54 mg/dL سے کم ریڈنگ",
                    "none": _NONE, "not_sure": _NOT_SURE, "other": _OTHER},
    },
    "missed_meal": {
        "text": "کیا آج کوئی کھانا چھوٹ گیا، یا دیر سے کھایا گیا؟",
        "clarify": "کیا آج کوئی کھانا چھوڑا گیا، یا دیر سے کھایا گیا؟",
        "options": dict(_YNO),
    },
    "glucagon": {
        "text": "کیا آپ کے گھر میں پہلے سے گلوکاگون انجیکشن کی کٹ موجود ہے؟",
        "clarify": "کیا گھر میں گلوکاگون کی کٹ ہے؟",
        "options": dict(_YNO),
    },
}
