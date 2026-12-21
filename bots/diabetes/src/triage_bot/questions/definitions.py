"""The question registry.

Questions are data. Each one declares:
  id, text, kind, options and how each option maps to state, the variables it
  affects, when it is relevant, its priority, whether it is safety-critical,
  the rules it can help resolve, and the text used when it has to be re-asked.

kind
  single    one option (WhatsApp reply buttons when there are 3 or fewer)
  multi     tick all that apply (a list on WhatsApp)
  glucose   type a meter reading; the deterministic parser in
            readings/glucose.py reads it. Options cover HI / LO / cannot check.

The question selector (questions/selector.py) decides WHICH question to ask.
Nothing here decides a tier.

Special option ids:
  other     "Other / type your answer" - free text goes to the NLU layer
  not_sure  sets the question's variables to UNKNOWN
  none      multi-select only: sets the options shown in THIS question to FALSE
"""

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from ..rules.definitions import (
    A_ACTIVE, B_ACTIVE, C_ACTIVE, FOOT_CONTEXT, GATE_OK, INFECTION_SIGNS, KETONE_CHECK_INDICATED,
    NO_DIAGNOSIS,
)
from ..rules.logic import AllOf, Expr, Possibly, Var

YES_ALIASES = ("yes", "y", "yeah", "yep", "yup", "haan", "han", "haa", "ji", "ji haan", "jee", "g", "hn")
NO_ALIASES = ("no", "n", "nope", "nah", "nahi", "nahin", "na", "ji nahi", "nai")
NOT_SURE_ALIASES = ("not sure", "unsure", "i'm not sure", "im not sure", "i am not sure", "don't know",
                    "dont know", "i don't know", "i dont know", "idk", "maybe", "pata nahi", "not certain",
                    "maloom nahi", "malum nahi")
NONE_ALIASES = ("none", "none of these", "none of them", "nothing", "no symptoms", "koi nahi", "kuch nahi")


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    sets: Tuple[Tuple[str, str], ...] = ()  # single-select: (variable, value) pairs
    var: Optional[str] = None               # multi-select: variable this box sets TRUE
    aliases: Tuple[str, ...] = ()

    def mapping(self) -> Dict[str, str]:
        return dict(self.sets)


OTHER = Option("other", "Other / type your answer")
NOT_SURE = Option("not_sure", "I'm not sure", aliases=NOT_SURE_ALIASES)
NONE = Option("none", "None of these", aliases=NONE_ALIASES)
SOMETHING_ELSE = Option("other", "Something else (type it)")


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    kind: str  # "single", "multi" or "glucose"
    options: Tuple[Option, ...]
    priority: int
    resolves: Tuple[str, ...]  # rule ids this question can help resolve
    safety_critical: bool = False
    relevant_when: Optional[Expr] = None  # None = always relevant
    clarify_text: str = ""
    lead_in: str = ""  # one short line sent before this question starts a new block
    affects: Tuple[str, ...] = field(default=())
    input_hint: str = ""  # glucose questions: what to type
    # "I'm not sure" is a complete answer here: it is recorded as UNKNOWN and
    # the question is never asked again (no clarification re-ask, no G4). Used
    # only for context questions whose UNKNOWN the rules already handle safely.
    accept_unknown: bool = False

    def __post_init__(self):
        if not self.affects:
            if self.kind == "multi":
                vs = tuple(o.var for o in self.options if o.var)
            else:
                seen = []
                for o in self.options:
                    for v, _ in o.sets:
                        if v not in seen:
                            seen.append(v)
                vs = tuple(seen)
            object.__setattr__(self, "affects", vs)

    def option(self, option_id: str) -> Optional[Option]:
        for o in self.options:
            if o.id == option_id:
                return o
        return None


def _yes_no(var: str, yes_value: str, no_value: str, yes_label="Yes", no_label="No", extra_yes=(), extra_no=()):
    return (
        Option("yes", yes_label, sets=((var, yes_value),) + tuple(extra_yes), aliases=YES_ALIASES),
        Option("no", no_label, sets=((var, no_value),) + tuple(extra_no), aliases=NO_ALIASES),
        Option("not_sure", NOT_SURE.label, sets=((var, "unknown"),), aliases=NOT_SURE_ALIASES),
        OTHER,
    )


def _box(var: str, label: str) -> Option:
    return Option(var, label, var=var)


HAS_DX = Var("has_diabetes_diagnosis")
HAS_METER = Var("has_glucometer")

QUESTIONS: Tuple[Question, ...] = (
    # --- global safety (G1 / A3); A1 gate question in the clinician's words ----
    Question(
        id="safety_gate",
        text="First, a quick safety check.\n\n*Is the person who is unwell awake, answering you and able to "
             "swallow?*\n\nIf you are the one who is unwell and you're reading this, tap Yes.",
        kind="single",
        options=(
            Option("yes", "Yes", sets=(("awake_answering_swallowing", "true"), ("responding_normally", "true"),
                                       ("cannot_be_woken", "false"), ("unable_to_swallow", "false")),
                   aliases=YES_ALIASES),
            Option("no", "No", sets=(("awake_answering_swallowing", "false"),), aliases=NO_ALIASES),
            Option("not_sure", NOT_SURE.label, sets=(("awake_answering_swallowing", "unknown"),),
                   aliases=NOT_SURE_ALIASES),
            OTHER,
        ),
        priority=100, safety_critical=True, resolves=("G1", "A3", "A1"),
        clarify_text="Sorry, I need to be sure about this one.\n\nRight now, is the person *awake*, *answering "
                     "you* and *able to swallow*? If any of these is not true, tap No.",
    ),
    Question(
        id="safety_events",
        text="Has any of these happened during this illness?",
        kind="multi",
        options=(
            _box("unconscious", "Passed out or blacked out"),
            _box("seizure", "Had a fit or seizure"),
            _box("very_drowsy", "Very drowsy or can't stay awake"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=95, safety_critical=True, resolves=("G1", "A3"),
        clarify_text="Let me ask that again.\n\nDuring this illness, has there been any passing out, any fit, "
                     "or is the person very drowsy?",
    ),

    # --- symptom screen (multi-select; one variable per box) -----------------
    Question(
        id="symptom_screen",
        lead_in="Thank you. Now tell me what's going on.",
        text="Which of these do you have *right now*? Choose everything that applies.",
        kind="multi",
        options=(
            _box("shaking", "Shaky or trembling"),
            _box("sweating", "Sweating"),
            _box("hunger", "Very hungry"),
            _box("confused_or_drowsy", "Confused or drowsy"),
            _box("thirst", "Very thirsty"),
            _box("frequent_urination", "Passing urine a lot"),
            _box("fatigue", "Very tired"),
            _box("blurred_vision", "Blurred vision"),
            _box("vomiting", "Vomiting"),
            _box("abdominal_pain", "Stomach pain"),
            _box("breathing_changes", "Breathing fast or deep"),
            _box("unable_to_drink", "Can't drink or keep fluids down"),
            _box("fruity_breath", "Breath smells fruity or sweet"),
            _box("foot_problem", "A foot problem (wound, blister, pain, skin change)"),
            SOMETHING_ELSE, NONE,
        ),
        priority=80,
        resolves=("A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "D1", "D2", "D3", "D4"),
        clarify_text="Choose anything you have right now, or tap None of these.",
    ),

    # --- context --------------------------------------------------------------
    Question(
        id="diabetes_status",
        text="Have you ever been diagnosed with *diabetes (sugar)* by a doctor?",
        kind="single",
        options=_yes_no("has_diabetes_diagnosis", "true", "false"),
        priority=70, resolves=("B1", "B2", "B3", "C1", "C2"),
        clarify_text="Has a doctor ever diagnosed diabetes? If you really don't know, choose 'I'm not sure'.",
    ),

    # --- blood glucose reading (A1, B1/B3, C1) --------------------------------
    Question(
        id="glucose_unit",
        text="Thanks. Your meter showed *{pending_value}* - which unit is shown next to the number?",
        kind="single",
        options=(
            Option("mg_dl", "mg/dL", aliases=("mg", "mg/dl", "mgdl", "mg dl")),
            Option("mmol_l", "mmol/L", aliases=("mmol", "mmol/l", "mmol l")),
            Option("not_sure", NOT_SURE.label, aliases=NOT_SURE_ALIASES),
        ),
        affects=("glucose_reading_available", "glucose_unit_unclear"),
        priority=69, relevant_when=Var("glucose_unit_unclear"), resolves=("A1", "B3", "C1"),
        clarify_text="Most meters in Pakistan show mg/dL. Which one does yours show?",
    ),
    Question(
        id="glucose_access",
        lead_in="Next, your blood sugar level.",
        text="Do you have a *glucometer* (blood sugar meter) to check your sugar?",
        kind="single",
        options=(
            Option("yes", "Yes", sets=(("has_glucometer", "true"),), aliases=YES_ALIASES),
            Option("no", "No", sets=(("has_glucometer", "false"), ("glucose_reading_available", "false")),
                   aliases=NO_ALIASES),
            Option("not_sure", NOT_SURE.label,
                   sets=(("has_glucometer", "unknown"), ("glucose_reading_available", "false")),
                   aliases=NOT_SURE_ALIASES),
        ),
        # below glucose_value: once "Yes" is answered, the reading question
        # (relevant only then) is asked next instead of this one again
        priority=67, resolves=("A1", "B1", "B3", "C1"),
        clarify_text="Do you have a blood sugar meter you can use now?",
    ),
    Question(
        id="glucose_value",
        text="Please check your sugar now if you can, or use your most recent reading.\n\n"
             "*Type the number shown on the meter* (for example 145, or 8.1 mmol).",
        kind="glucose",
        options=(
            Option("hi", "Meter shows HI", aliases=("hi", "high", "meter shows hi", "shows hi", "it says hi")),
            Option("lo", "Meter shows LO", aliases=("lo", "meter shows lo", "shows lo", "it says lo")),
            Option("cannot_check", "I can't check right now",
                   sets=(("glucose_reading_available", "false"),),
                   aliases=("can't check", "cant check", "cannot check", "no", "skip", "no reading",
                            "i can't check", "i cant check", "not now", "nahi")),
        ),
        affects=("glucose_reading_available", "glucose_unit_unclear"),
        priority=68, relevant_when=HAS_METER, resolves=("A1", "B1", "B3", "C1"),
        clarify_text="Sorry, I couldn't read that as a meter reading.\n\nPlease type just the number on the "
                     "meter (for example 145), or tap one of the options.",
        input_hint="Type the reading, e.g. 145",
    ),

    # --- scenario B: diabetes type and medicines (ketone question gate) -------
    Question(
        id="diabetes_type",
        text="Which type of diabetes do you have?",
        kind="single",
        options=(
            Option("type2", "Type 2", sets=(("type_1_diabetes", "false"),), aliases=("type 2", "2", "t2", "t2d")),
            Option("type1", "Type 1", sets=(("type_1_diabetes", "true"),), aliases=("type 1", "1", "t1", "t1d")),
            Option("not_sure", "I don't know", sets=(("type_1_diabetes", "unknown"),),
                   aliases=NOT_SURE_ALIASES + ("other", "dont know", "i dont know")),
        ),
        # the type only decides whether ketones need asking (approved B1 / B3
        # action). "I don't know" is accepted as it is: the ketone question is
        # then simply asked (Gated, safety-first), so nothing is lost.
        priority=65, relevant_when=HAS_DX, resolves=("B2",), accept_unknown=True,
        clarify_text="",
    ),
    Question(
        id="medicines",
        text="Which diabetes medicines do you take? Choose all that apply.",
        kind="multi",
        options=(
            _box("takes_insulin", "Insulin"),
            _box("takes_sulfonylurea", "Glibenclamide or glimepiride"),
            _box("takes_sglt2", "Dapagliflozin or empagliflozin"),
            _box("takes_other_diabetes_medicine", "Metformin or other tablets"),
            NONE, NOT_SURE, OTHER,
        ),
        # asked before the type: an SGLT2 inhibitor alone decides the ketone question
        priority=66, relevant_when=HAS_DX, resolves=("B2", "A2"), accept_unknown=True,
        clarify_text="Choose the medicines you take, or 'None of these' if you take none.",
    ),
    Question(
        id="ketones",
        lead_in="A quick check about ketones.",
        text="Have you checked your *ketones* today?",
        kind="single",
        options=(
            Option("urine_high", "Urine strip: 2+ or more", sets=(("known_high_ketones", "true"),),
                   aliases=("2+", "3+", "4+", "urine 2+", "high")),
            Option("urine_low", "Urine strip: negative, trace or 1+", sets=(("known_high_ketones", "false"),),
                   aliases=("1+", "trace", "negative", "urine negative")),
            Option("blood_high", "Blood ketones: 3.0 or more", sets=(("known_high_ketones", "true"),)),
            Option("blood_low", "Blood ketones: below 3.0", sets=(("known_high_ketones", "false"),)),
            Option("not_checked", "I haven't checked", sets=(("known_high_ketones", "false"),),
                   aliases=("not checked", "haven't checked", "havent checked", "no", "can't check",
                            "cant check", "no strips", "nahi")),
            Option("not_sure", NOT_SURE.label, sets=(("known_high_ketones", "unknown"),),
                   aliases=NOT_SURE_ALIASES),
        ),
        priority=59, relevant_when=AllOf(Possibly(KETONE_CHECK_INDICATED), Possibly(B_ACTIVE)),
        resolves=("B2",),
        clarify_text="If you haven't tested your ketones, choose 'I haven't checked'. Otherwise choose what "
                     "the strip or meter showed.",
    ),

    # --- scenario C: undiagnosed ----------------------------------------------
    Question(
        id="c_other_symptoms",
        text="Have you noticed either of these?",
        kind="multi",
        options=(
            _box("weight_loss", "Clearly losing weight without trying"),
            _box("slow_healing_sores", "Sores or cuts that heal slowly"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=58, relevant_when=Possibly(NO_DIAGNOSIS), resolves=("C1", "C2"),
        clarify_text="Have you lost weight without trying, or do you have sores that are slow to heal?",
    ),
    Question(
        id="c_red_flags",
        text="Is either of these happening?",
        kind="multi",
        options=(
            _box("rapid_worsening", "It's getting worse quickly"),
            _box("diarrhoea", "Diarrhoea"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=57, relevant_when=Possibly(C_ACTIVE), resolves=("C2", "C1"),
        clarify_text="Let me ask that again.\n\nIs it getting worse quickly, or do you have diarrhoea?",
    ),

    # --- scenario D: foot ------------------------------------------------------
    Question(
        id="foot_red_flags",
        lead_in="Let's look at the foot. Compare it with the other foot if you can.",
        text="Do you notice any of these?",
        kind="multi",
        options=(
            _box("foot_redness_spreading", "Redness that is spreading (more than 2 cm from a wound, or up the foot)"),
            _box("fever", "Fever or chills"),
            _box("foot_colour_change", "A very different colour from the other foot"),
            _box("foot_temperature_difference", "Much hotter or colder than the other foot"),
            _box("foot_black_or_blue", "Black or blue toes or skin"),
            _box("foot_cold_pale_painful", "Suddenly cold, pale or blue, and painful"),
            _box("foot_new_severe_pain_numb", "New severe pain in a foot that is usually numb"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=56, relevant_when=FOOT_CONTEXT, resolves=("D3", "D1"),
        clarify_text="Have another look and choose anything you notice, or choose 'None of these'.",
    ),
    Question(
        id="foot_infection",
        text="On or around the problem area, do you see any of these?",
        kind="multi",
        options=(
            _box("foot_redness", "Redness"),
            _box("foot_swelling", "Swelling"),
            _box("foot_warmth", "Warm to touch"),
            _box("foot_discharge", "Fluid or pus coming out"),
            _box("foot_odour", "A bad smell"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=55, relevant_when=FOOT_CONTEXT, resolves=("D2", "D1", "D4"),
        clarify_text="Choose anything you notice on or around the area, or choose 'None of these'.",
    ),
    Question(
        id="foot_infection_escalation",
        text="And is any of these true?",
        kind="multi",
        options=(
            _box("foot_crackling", "Crackling feeling under the skin"),
            _box("foot_generally_unwell", "Feeling generally unwell"),
            _box("glucose_suddenly_very_high", "Sugar suddenly much higher than usual"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=54, relevant_when=INFECTION_SIGNS, resolves=("D2",),
        clarify_text="Choose anything that is true, or choose 'None of these'.",
    ),
    Question(
        id="foot_skin",
        text="Is the skin of the foot broken anywhere? Choose all that apply.",
        kind="multi",
        options=(
            _box("foot_wound", "A wound, cut, sore or ulcer"),
            _box("foot_blister", "A blister"),
            _box("foot_bleeding_callus", "A callus (hard skin) that is bleeding"),
            _box("foot_wound_not_healing_2wk", "A wound that hasn't healed after 2 weeks"),
            Option("none", "No - the skin isn't broken (e.g. dry skin, a callus that isn't bleeding, or discomfort)",
                   aliases=NONE_ALIASES + ("no",)),
            NOT_SURE, OTHER,
        ),
        priority=50, relevant_when=FOOT_CONTEXT, resolves=("D4", "D2", "D1"),
        clarify_text="Is there any wound, blister, cut or bleeding on the foot? If not, choose 'No - the skin "
                     "isn't broken'.",
    ),

    # --- scenario A: escalation (A1), history (A2) ------------------------------
    Question(
        id="hypo_escalation",
        lead_in="A couple of quick questions about this low sugar.",
        text="Since this started, has either of these happened?",
        kind="multi",
        options=(
            _box("hypo_treated_3x_still_low", "Had sugar 3 times already and it's still low"),
            _box("hypo_symptoms_worsening", "The symptoms are getting worse"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=40, relevant_when=AllOf(A_ACTIVE, GATE_OK), resolves=("A1",),
        clarify_text="Let me ask that again.\n\nHave you already had sugar 3 times and it's still low, or are "
                     "the symptoms getting worse?",
    ),
    Question(
        id="hypo_frequency",
        lead_in="Now some background about low-sugar episodes in general, not just today.",
        text="How often have low-sugar episodes been happening lately?",
        kind="single",
        options=(
            Option("rare", "This is the first in a long while",
                   sets=(("recurrent_hypos", "false"), ("hypos_2plus_this_week", "false"))),
            Option("recurrent", "They keep happening, but less than 2 a week",
                   sets=(("recurrent_hypos", "true"), ("hypos_2plus_this_week", "false"))),
            Option("2plus_week", "2 or more in the past week",
                   sets=(("recurrent_hypos", "true"), ("hypos_2plus_this_week", "true"))),
            Option("not_sure", NOT_SURE.label,
                   sets=(("recurrent_hypos", "unknown"), ("hypos_2plus_this_week", "unknown")),
                   aliases=NOT_SURE_ALIASES),
            OTHER,
        ),
        priority=39, relevant_when=A_ACTIVE, resolves=("A2",),
        clarify_text="Roughly, how many low-sugar episodes have there been recently?",
    ),
    Question(
        id="hypo_history",
        text="Has any of these ever happened? Choose all that apply.",
        kind="multi",
        options=(
            _box("severe_past_hypo", "A low so bad that someone else had to help"),
            _box("night_hypos", "Lows at night, or waking up from a low"),
            _box("does_not_notice_hypos", "Often not feeling the warning signs of a low"),
            _box("recent_reading_below_54", "A meter reading below 54 mg/dL recently"),
            NONE, NOT_SURE, OTHER,
        ),
        priority=38, relevant_when=A_ACTIVE, resolves=("A2",),
        clarify_text="Choose anything that has happened, or 'None of these'.",
    ),

    # --- information the clinician asked to collect (never changes a tier) -----
    Question(
        id="missed_meal",
        text="Has a meal been missed or delayed today?",
        kind="single",
        options=_yes_no("missed_meal", "true", "false"),
        priority=30, resolves=("A2",),
        clarify_text="Was a meal skipped or delayed today?",
    ),
    Question(
        id="glucagon",
        text="Do you already have a *glucagon* injection kit at home?",
        kind="single",
        options=_yes_no("has_glucagon", "true", "false"),
        priority=30, resolves=("A3",),
        clarify_text="Is there a glucagon kit at home?",
    ),
)

QUESTIONS_BY_ID: Dict[str, Question] = {q.id: q for q in QUESTIONS}
