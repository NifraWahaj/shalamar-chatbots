"""All patient-facing wording outside the question registry.

SOURCE: the "Chatbot Action" column of the approved rules (Revision 2,
clinical review Dr Hafeeza Naz). Kept apart from the rule engine so the
clinical team can change words without touching any clinical logic.

Wording rules (enforced by safety/output_guard.py as well):
  - never state or imply a diagnosis (G3); say the symptoms "can be serious
    and need action" instead
  - never give a dose of any diabetes medicine, or advise starting / stopping
    one (G2)
  - never mention tiers, rule ids or internal state
  - every number shown (15 g, 150 ml, 70 mg/dL, 2+ ...) is from the approved text

Where the approved text needed adapting into a sentence, the adaptation is
listed in docs/CLINICAL_RULES.md ("Wording adaptations").
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from ..state.models import PatientState, Tri

BANNER = ("Academic prototype. Clinical rules approved by Dr Hafeeza Naz (Revision 2, 25 Oct 2026); the "
          "software itself is still under clinical validation. Not for real patient use.")

# sent as separate short messages, the way a person would type them
INTRO = (
    "Assalam-o-Alaikum! I'm the *Shalamar Diabetes Helper*.",
    "I'll ask a few quick questions - mostly you just tap an answer - and then tell you what to do now and "
    "where to get care: at home, at a clinic, or at emergency.\n\nIf you're messaging for someone else, "
    "answer for them.",
    "If someone has passed out, is having a fit, can't be woken or can't swallow, *call Rescue 1122 now* - "
    "don't wait for me.\n\nI can't diagnose, and I can't give advice on medicine doses.",
)

# G2 (approved): never calculate / suggest / change any diabetes medicine dose,
# never advise starting or stopping a medicine, never give insulin-to-carb ratios
SCOPE_MEDICINES = ("I'm sorry, I can't help with medicine doses. I can't work out a dose of insulin or any other "
                   "diabetes medicine, suggest changing one, tell you to start or stop a medicine, or give "
                   "insulin-to-carb ratios.\n\n*Please discuss dose changes with your doctor.* And *do not stop your insulin "
                   "when you are ill - contact your doctor about the dose.*\n\nI can still help you work out "
                   "what to do and where to get care for how you're feeling now.")

CLARIFY_PREFIX = "No problem, that one can be hard to answer."
RESTARTED = "No problem - let's start again."
UPDATED_PREFIX = "Thanks for telling me. That changes my advice:"
MORE_INFO_PREFIX = "Thanks for telling me. Let me check one more thing."
UNCHANGED = "Thanks. My advice is still the same as above. If anything changes, just message me again."
UNCERTAIN_PREFIX = ("Some answers weren't clear, so to stay on the safe side I'm giving you the more urgent "
                    "advice.")
CLOSING = ("If anything changes or you notice new symptoms, message me again.\nType *restart* to start a new "
           "check.")

MULTI_HINT = "Choose all that apply."
TEXT_REPLY_HINT_SINGLE = "Reply with the number of your answer."
TEXT_REPLY_HINT_MULTI = "Reply with the numbers of all that apply - for example 1, 3."
TEXT_REPLY_HINT_GLUCOSE = "Type the number on your meter (e.g. 145 or 8.1 mmol). Or reply HI, LO, or SKIP if you can't check."

# --- readings ----------------------------------------------------------------

READING_NONE = "No problem - I'll go by the symptoms instead."
READING_UNIT_UNKNOWN = ("No problem. As we can't be sure of the unit, I won't use that number - I'll go by the "
                        "symptoms instead.")
READING_UNREADABLE_GAVE_UP = "I still couldn't read that as a meter reading, so I'll go by the symptoms instead."


def reading_ack(state: PatientState) -> Optional[str]:
    g = state.glucose
    if g is None:
        return None
    if g.kind == "HI":
        return "Thanks - the meter shows *HI*, which means the sugar is too high for the meter to measure."
    if g.kind == "LO":
        return "Thanks - the meter shows *LO*, which means the sugar is too low for the meter to measure."
    text = f"Thanks - I've noted *{g.display()}*."
    if g.out_of_meter_range:
        side = "very high" if g.mg_dl >= 400 else "very low"
        text += f" That's outside what home meters usually show, so I'll treat it as {side}."
    return text


# --- emergency (Tier 3) --------------------------------------------------------

EMERGENCY_HEAD = "*Call Rescue 1122 or go to the nearest emergency now.*"
EMERGENCY_WHERE = "Go to the emergency department at Shalamar Hospital, or the nearest emergency department."
WHILE_WAITING = ("*While you wait for help:*\n"
                 "- Do NOT put food, drink or sugar into the mouth of someone who is drowsy, unconscious or "
                 "having a fit.\n"
                 "- Place them in the recovery position (on their side).\n"
                 "- Stay with them.")

EMERGENCY_FRAMING = {
    "G1": "What you've described needs emergency care right now.",
    "A3": "These symptoms can be serious and need emergency care right now.",
    "B2": "These symptoms can be serious and need emergency care right now.",
    "C2": ("These symptoms can be serious and need action now - this may already be a diabetes emergency, not "
           "just diabetes starting."),
    "D3": "These changes in the foot need hospital care straight away.",
    "D2-ESC": "The signs you've described in the foot need hospital care straight away.",
}

GLUCAGON_YES = ("Since you have glucagon at home: if you have been shown how to use it, you can use it as you were "
                "taught while you wait for help. Don't let it delay calling Rescue 1122.")
GLUCAGON_NO = "OK. Please call Rescue 1122 or go to the nearest emergency now, and follow the steps above while you wait."


def emergency_text(primary: str, triggered: List[str]) -> str:
    parts = [EMERGENCY_HEAD, EMERGENCY_FRAMING.get(primary, EMERGENCY_FRAMING["G1"]), EMERGENCY_WHERE]
    if {"G1", "A3"} & (set(triggered) | {primary}):
        parts.append(WHILE_WAITING)
    return "\n\n".join(parts)


# --- destinations (approved routing) ---------------------------------------------

CLINIC_SHORT = "a diabetes clinic or medical OPD"
CLINIC = CLINIC_SHORT + " (SiDER / Shalamar, or the nearest medical OPD)"
FOOT_CLINIC = ("a diabetic foot clinic or a hospital OPD with surgical cover (SiDER / Shalamar, or the nearest "
               "hospital) - not a BHU")
URGENT_WHEN = "today if you can, and within 48 hours at most"

# --- one decision per conversation -------------------------------------------------
#
# The engine makes exactly one decision: the highest triggered level, and among
# rules of that level the most time-critical (MESSAGE_PRECEDENCE). Each rule's
# wording is therefore split into parts so the renderer can compose ONE
# consistent message from it:
#
#   head / where / reason   the outcome - used ONLY when this rule is the
#                           deciding rule
#   also                    when another rule decides: what to also get checked
#                           at that same visit (no competing timeframe)
#   actions                 what to do now (self-care), always shown
#   escalations             approved "if this happens, get help sooner"
#                           criteria; shown only if more urgent than the decision
#
# `rank` orders timeframes: 1 same day, 2 within 24 h / today-or-48 h,
# 3 24-48 h / 48 h, 4 a few days, 5 within 1 week, 9 home care.

def _has_reading(state: PatientState) -> bool:
    return state.get("glucose_reading_available") == Tri.TRUE


def _is(state: PatientState, var: str) -> bool:
    return state.get(var) == Tri.TRUE


def hypo_steps(state: PatientState) -> str:
    sugar = ("1. Take 15 g of fast-acting sugar *now*:\n"
             "   - 3-4 teaspoons of sugar dissolved in half a glass of water, OR\n"
             "   - about 150 ml (half a glass) of regular juice or a regular (non-diet) soft drink.\n"
             "   Avoid chocolate, biscuits or fatty food for this first treatment.\n")
    if _has_reading(state):
        return sugar + ("2. Recheck your blood sugar after 15 minutes.\n"
                        "3. If it is still low (below 70 mg/dL), repeat step 1 - up to 3 times in total.\n"
                        "4. Once it is above 70 mg/dL, eat a snack or a meal if your next meal is more than 1 "
                        "hour away.")
    return sugar + ("2. After 15 minutes, check again: how you feel, or your sugar if you can get a meter.\n"
                    "3. If you're still low (symptoms not settled, or below 70 mg/dL), repeat step 1 - up to 3 "
                    "times in total.\n"
                    "4. Once you feel better (or the sugar is above 70 mg/dL), eat a snack or a meal if your "
                    "next meal is more than 1 hour away.")


def _hypo_reading_line(state: PatientState) -> str:
    g = state.glucose
    if g is None:
        return ""
    if g.kind == "LO":
        return "The meter shows LO (too low to measure)."
    if g.comparable() < 54:
        return "Your reading is below 54 mg/dL."
    if g.comparable() < 70:
        return "Your reading is below 70 mg/dL."
    return ""


def _hypo_lead(state: PatientState) -> str:
    """Why hypo treatment is being given. Without a reading the approved rule is 'treat on symptoms'."""
    line = _hypo_reading_line(state)
    if line:
        return line
    return ("Some of the symptoms you chose (shaky, sweaty, very hungry, confused) can be a sign of low sugar. "
            "With no meter reading, the advice is to treat it as a low.")


STEPS_ALREADY_SENT = ("Keep following the low-sugar steps I sent above: 15 g of fast-acting sugar, recheck after "
                      "15 minutes, repeat up to 3 times, then a snack or meal if the next meal is more than 1 "
                      "hour away.")


def interim_hypo(state: PatientState) -> str:
    """Sent as soon as A1 applies, before the remaining questions (approved A1: gate question first,
    then walk the patient through self-treatment). It is first aid, not the triage decision."""
    return "\n\n".join(["*While we finish, treat the low sugar now.*", _hypo_lead(state), hypo_steps(state)])


def _hypo_history_reasons(state: PatientState) -> List[str]:
    r = []
    if _is(state, "hypos_2plus_this_week"):
        r.append("there have been 2 or more low-sugar episodes in the past week")
    elif _is(state, "recurrent_hypos"):
        r.append("low-sugar episodes keep happening")
    if _is(state, "severe_past_hypo"):
        r.append("there has been a severe low before")
    if _is(state, "night_hypos"):
        r.append("lows happen at night")
    if _is(state, "does_not_notice_hypos"):
        r.append("the warning signs of a low aren't always felt")
    g = state.glucose
    if (g is not None and g.comparable() < 54) or _is(state, "recent_reading_below_54"):
        r.append("there has been a reading below 54 mg/dL")
    return r


def _tell_the_doctor(state: PatientState) -> str:
    meds = [label for var, label in (("takes_insulin", "insulin"),
                                     ("takes_sulfonylurea", "glibenclamide or glimepiride"),
                                     ("takes_sglt2", "dapagliflozin or empagliflozin"),
                                     ("takes_other_diabetes_medicine", "other diabetes tablets"))
            if _is(state, var)]
    items = []
    if meds:
        items.append("which medicines you take (" + ", ".join(meds) + ")")
    if _is(state, "missed_meal"):
        items.append("that a meal was missed or delayed")
    return ("When you see the doctor, tell them " + _join(items) + ".") if items else ""


def _reading_line(state: PatientState) -> str:
    g = state.glucose
    if g is None:
        return ""
    if g.kind == "HI":
        return "Your meter shows *HI* (too high for it to measure)."
    if g.kind == "LO":
        return "Your meter shows *LO* (too low for it to measure)."
    return f"Your reading: *{g.display()}*."


_SYMPTOM_WORDS = (("thirst", "very thirsty"), ("frequent_urination", "passing urine a lot"),
                  ("fatigue", "very tired"), ("blurred_vision", "blurred vision"))


def _hyper_symptoms(state: PatientState) -> str:
    return _join([w for v, w in _SYMPTOM_WORDS if _is(state, v)])


NO_PAIN_WARNING = ("Don't be reassured if it doesn't hurt - nerve damage in diabetes can make foot problems "
                   "almost painless.")
FOOT_CARE = ("*Daily foot care:*\n"
             "- Check your feet every day - use a mirror, or ask a family member.\n"
             "- Wash and dry between the toes. Moisturise the feet, but not between the toes.\n"
             "- Don't walk barefoot, indoors or outdoors. Check inside your shoes before putting them on.\n"
             "- Don't cut corns yourself, and don't use hot-water bottles or heaters on your feet.")
C_NO_RELATIVE_MEDS = "Please don't start a relative's diabetes medicines."
C_TEST_WHERE = ("Get a *fasting blood sugar* or an *HbA1c* test at a BHU, laboratory or clinic.")
A2_WHERE = ("Go to SiDER / Shalamar, or the nearest medical OPD - not a BHU, because BHU staff can't adjust "
            "insulin or sulfonylurea tablets (glibenclamide, glimepiride). This is not an emergency.")
CLINIC_NOT_BHU = "Go to " + CLINIC + " rather than a BHU."
FOOT_SAME_DAY_IF = (1, "redness, swelling, warmth, discharge or a bad smell appears in the foot: get it checked "
                       "the same day at " + FOOT_CLINIC)
HYPO_URGENT_IF = (2, "the sugar is still below 70 mg/dL after 3 treatments, or the symptoms get worse: see a doctor "
                     "urgently, " + URGENT_WHEN + ", at " + CLINIC_SHORT)


def _a1u_reason(state: PatientState) -> str:
    reasons = []
    g = state.glucose
    if g is not None and g.comparable() < 54:
        reasons.append("the reading is below 54 mg/dL" if g.kind != "LO" else "the meter shows LO")
    if _is(state, "hypo_treated_3x_still_low"):
        reasons.append("the sugar is still low after 3 treatments")
    if _is(state, "hypo_symptoms_worsening"):
        reasons.append("the symptoms are getting worse")
    return ("Because " + _join(reasons) + ", a doctor needs to review this.") if reasons else \
        "A doctor needs to review this."


def _a2_reason(state: PatientState) -> str:
    r = _hypo_history_reasons(state)
    return ("Because " + _join(r) + ", your diabetes treatment should be reviewed.") if r else \
        "Your diabetes treatment should be reviewed."


def _c1u_reason(state: PatientState) -> str:
    reasons = []
    if _is(state, "weight_loss") and (_is(state, "thirst") or _is(state, "frequent_urination")):
        reasons.append("clear weight loss together with thirst or passing urine a lot")
    if state.glucose is not None and state.glucose.comparable() >= 300:
        reasons.append("a reading of " + ("HI" if state.glucose.kind == "HI" else state.glucose.display())
                       + " (300 mg/dL or more)")
    return ("You've described " + _join(reasons) + ".") if reasons else ""


def _hypo_actions(state: PatientState, steps_sent: bool) -> List[str]:
    if _is(state, "hypo_treated_3x_still_low"):
        return []
    if steps_sent:
        return [STEPS_ALREADY_SENT]
    return ["*Treat the low sugar now.*\n\n" + _hypo_lead(state) + "\n\n" + hypo_steps(state)]


@dataclass(frozen=True)
class Card:
    head: str                     # the decision headline (only when this rule decides)
    rank: int                     # timeframe urgency (see above)
    where: Callable = lambda s: ""
    reason: Callable = lambda s: ""
    also: Callable = lambda s: ""  # one line when another rule decides; "" = nothing to add to the visit
    actions: Callable = lambda s, sent: []
    escalations: Tuple = ()


CARDS: Dict[str, Card] = {
    "A1": Card("*You can manage this at home.*", 9,
               actions=_hypo_actions, escalations=(HYPO_URGENT_IF,)),
    "A1-U": Card("*See a doctor urgently - " + URGENT_WHEN + ".*", 2,
                 where=lambda s: "Go to " + CLINIC + ".", reason=_a1u_reason,
                 also=lambda s: "the low sugar episode - a doctor should review it",
                 actions=_hypo_actions),
    "A2": Card("*See a doctor within 1 week for a treatment review.*", 5,
               where=lambda s: A2_WHERE, reason=_a2_reason,
               also=lambda s: "your low-sugar episodes - ask for a review of your diabetes treatment",
               actions=lambda s, sent: [x for x in [_tell_the_doctor(s)] if x]),
    "A2-48H": Card("*See a doctor within 24-48 hours for a treatment review.*", 3,
                   where=lambda s: A2_WHERE, reason=_a2_reason,
                   also=lambda s: "your low-sugar episodes - ask for a review of your diabetes treatment",
                   actions=lambda s, sent: [x for x in [_tell_the_doctor(s)] if x]),
    "B1": Card("*See a doctor within 1 week.*", 5,
               where=lambda s: CLINIC_NOT_BHU,
               reason=lambda s: ("You reported: " + _hyper_symptoms(s) + ". These symptoms should be checked.")
               if _hyper_symptoms(s) else "These symptoms should be checked.",
               also=lambda s: "your high-sugar symptoms (" + (_hyper_symptoms(s) or "as described") + ")"),
    "B3-ROUTINE": Card("*See a doctor within 1 week.*", 5, where=lambda s: CLINIC_NOT_BHU,
                       reason=lambda s: _reading_line(s) + " In the 250-300 mg/dL range, a doctor should see you "
                                                           "within 1 week.",
                       also=lambda s: "your blood sugar reading (" + (s.glucose.display() if s.glucose else "") + ")"),
    "B3-24H": Card("*See a doctor within 24 hours.*", 2, where=lambda s: CLINIC_NOT_BHU,
                   reason=lambda s: _reading_line(s) + " Above 300 mg/dL, a doctor should see you within 24 hours.",
                   also=lambda s: "your blood sugar reading (" + (s.glucose.display() if s.glucose else "") + ")"),
    "B3-SAMEDAY": Card("*See a doctor today.*", 1, where=lambda s: CLINIC_NOT_BHU,
                       reason=lambda s: _reading_line(s) + " At 400 mg/dL or more (or HI), a doctor should see "
                                                           "you the same day.",
                       also=lambda s: "your blood sugar reading (" + ("HI" if s.glucose and s.glucose.kind == "HI"
                                                                      else s.glucose.display() if s.glucose else "")
                       + ")"),
    "C1": Card("*Get a diabetes test within 1 week.*", 5,
               where=lambda s: C_TEST_WHERE + " This is not an emergency.",
               reason=lambda s: "These symptoms should be checked with a diabetes test.",
               also=lambda s: "a diabetes test (fasting blood sugar or HbA1c)",
               actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "C1-FEWDAYS": Card("*Get a diabetes test within the next few days.*", 4,
                       where=lambda s: C_TEST_WHERE + " This is not an emergency.",
                       reason=lambda s: _reading_line(s) + " With a reading of 200-299 mg/dL, a test is needed "
                                                           "within a few days.",
                       also=lambda s: "a diabetes test (fasting blood sugar or HbA1c)",
                       actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "C1-U": Card("*Get a diabetes test within 24 hours.*", 2,
                 where=lambda s: C_TEST_WHERE + " This isn't an emergency, but please don't delay.",
                 reason=_c1u_reason,
                 also=lambda s: "a diabetes test (fasting blood sugar or HbA1c)",
                 actions=lambda s, sent: [C_NO_RELATIVE_MEDS]),
    "D1": Card("*You can look after this at home.*", 9,
               actions=lambda s, sent: [FOOT_CARE + "\n\n" + NO_PAIN_WARNING],
               escalations=((3, "a wound, blister, cut or bleeding appears on the foot: have it checked by a "
                                 "trained foot-care professional within 24-48 hours"), FOOT_SAME_DAY_IF)),
    "D4": Card("*Have the foot checked by a trained foot-care professional within 24-48 hours.*", 3,
               where=lambda s: "For example at a diabetic foot clinic.",
               reason=lambda s: "Any break in the skin of the foot needs a professional review, even if it looks "
                                "stable.",
               also=lambda s: "the break in the skin of your foot - ideally by a trained foot-care professional",
               actions=lambda s, sent: [NO_PAIN_WARNING], escalations=(FOOT_SAME_DAY_IF,)),
    "D2-48H": Card("*Get the wound checked within 48 hours.*", 3,
                   where=lambda s: "Go to " + FOOT_CLINIC + ".",
                   reason=lambda s: "A wound that hasn't healed after 2 weeks needs a professional review.",
                   also=lambda s: "the wound that hasn't healed - at a diabetic foot clinic or hospital OPD with "
                                  "surgical cover",
                   actions=lambda s, sent: [NO_PAIN_WARNING], escalations=(FOOT_SAME_DAY_IF,)),
    "D2-SAMEDAY": Card("*Get the foot checked today.*", 1,
                       where=lambda s: "Go to " + FOOT_CLINIC + ".",
                       reason=lambda s: "Redness, swelling, warmth, discharge or a bad smell in a diabetic foot can "
                                        "become serious within days, and may need decisions about cleaning the "
                                        "wound, an X-ray or antibiotics.",
                       also=lambda s: "the foot (redness, swelling, warmth, discharge or smell) - at a diabetic "
                                      "foot clinic or hospital OPD with surgical cover"),
}


# --- safety-net lists: when to switch to emergency (from each scenario's Tier 3 rules) ----

ALSO_HEAD = "*At the same visit, also get checked:*"
SOONER_HEAD = "*Get help sooner if things change:*"


def sooner_line(item: str) -> str:
    return "- If " + item + "."


NET_HEAD = "*Call Rescue 1122 or go to the nearest emergency now if:*"
NET = {
    "A": ("the person can't be woken, has a fit, can't swallow or is very drowsy - and then don't put food, "
          "drink or sugar into their mouth"),
    "B": "there is vomiting, drowsiness, fast or deep breathing, or not being able to drink",
    "C": ("things get worse quickly, or there is vomiting, diarrhoea, stomach pain, drowsiness or confusion, or "
          "fast or deep breathing"),
    "D": ("foot redness spreads (more than 2 cm from the wound or up the foot), there is fever or chills, toes "
          "or skin turn black or blue, or the foot becomes suddenly cold, pale or blue and painful, or there "
          "is new severe pain in a numb foot"),
    "D2": "with these foot signs, there is crackling under the skin, you feel generally unwell, or the sugar "
          "suddenly goes very high",
}


def safety_net(keys: List[str]) -> str:
    return NET_HEAD + "\n" + "\n".join("- " + NET[k] for k in keys)


NO_MATCHING_RULE = ("*Thanks - from what you've told me, I haven't found any of the warning signs I check for "
                    "right now.*\n\nIf you feel unwell or are worried, contact your doctor, diabetes clinic or "
                    "BHU.\n\nCall Rescue 1122 or go to the nearest emergency if someone passes out, has a fit, "
                    "can't be woken, is very drowsy or can't swallow.")

# used by the output guard if a message ever contains prohibited wording
SAFE_FALLBACK = {
    4: EMERGENCY_HEAD + "\n\nThese symptoms can be serious and need action. " + EMERGENCY_WHERE,
    3: ("These symptoms can be serious and need action. Please see a doctor at " + CLINIC + ", " + URGENT_WHEN
        + ". If things get worse, call Rescue 1122 or go to the nearest emergency."),
    2: ("Please see a doctor at " + CLINIC + " within 1 week. If things get worse, call Rescue 1122 or go to "
        "the nearest emergency."),
    1: ("Please keep an eye on how you feel. If things do not improve, contact your doctor or BHU. If things get "
        "worse, call Rescue 1122 or go to the nearest emergency."),
    0: ("Sorry, I can't show that message. If you are unwell or worried, please contact your doctor or BHU, or "
        "call Rescue 1122 / go to the nearest emergency if it is urgent."),
}


def _join(items: List[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
