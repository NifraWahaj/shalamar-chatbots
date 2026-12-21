"""Every clinical variable the engine knows about.

SOURCE: docs/clinical_logic_approved_rev2.xlsx ("Clinical Triage Rules -
Approved for Diabetes WhatsApp Triage Chatbot", Revision 2, 25 October 2026,
clinical review Dr Hafeeza Naz). The `rules` field records which approved
rules a variable comes from, so nothing here exists without a source.

Each variable is tri-state (TRUE / FALSE / UNKNOWN). The numeric blood glucose
reading is NOT a variable: it is stored on the patient state as a
GlucoseReading (state/models.py) and compared by rules through the Glucose()
expression (rules/logic.py). `glucose_reading_available` is the tri-state
variable that says whether such a reading exists.

`role` says how a variable is used:
  criteria   read by at least one rule (the default)
  collect    information the clinician asked the bot to collect ("Also ask
             ...") that is shown back to the patient but never changes a tier
  flow       conversation mechanics (e.g. "has a glucometer"), not clinical

`emergency_value` marks the G1 safety variables and the value that indicates an
emergency. The NLU merge step keeps that value when two extractors disagree
(G4: default to the higher-urgency tier).

`nlu_settable` is False for variables that only the deterministic reading
parser may set; the NLU layer (keyword or LLM) cannot write them.
"""

from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Variable:
    name: str
    description: str
    group: str
    rules: Tuple[str, ...]
    emergency_value: Optional[str] = None  # "true" / "false" for G1 variables
    role: str = "criteria"
    nlu_settable: bool = True


_VARS = [
    # --- global safety (G1, A3) -------------------------------------------------
    Variable("awake_answering_swallowing",
             "the person is awake, answering and able to swallow (the clinician's gate question)",
             "safety", ("G1", "A3", "A1"), "false", nlu_settable=False),
    Variable("unconscious", "has lost consciousness / passed out during this illness", "safety", ("G1", "A3"), "true"),
    Variable("seizure", "has had a seizure or fit", "safety", ("G1", "A3"), "true"),
    Variable("cannot_be_woken", "cannot be woken up", "safety", ("G1",), "true"),
    Variable("responding_normally", "is awake and responding normally", "safety", ("G1", "A3"), "false"),
    Variable("unable_to_swallow", "is unable to swallow safely", "safety", ("G1", "A3", "A1"), "true"),
    Variable("very_drowsy", "is very drowsy / cannot stay awake", "safety", ("G1",), "true"),

    # --- scenario A: hypoglycaemia ----------------------------------------------
    Variable("shaking", "shaky / shaking / trembling", "hypo_symptom", ("A1",)),
    Variable("sweating", "sweaty / sweating", "hypo_symptom", ("A1",)),
    Variable("hunger", "feeling very hungry / increased hunger", "hypo_symptom", ("A1", "C1")),
    Variable("confused_or_drowsy", "confused, mildly confused or drowsy", "shared_symptom", ("A1", "B2", "C2")),
    Variable("hypo_treated_3x_still_low", "has already had fast-acting sugar 3 times and is still low",
             "hypo_escalation", ("A1",)),
    Variable("hypo_symptoms_worsening", "low-sugar symptoms are getting worse", "hypo_escalation", ("A1",)),
    Variable("recurrent_hypos", "keeps having low blood sugar (hypo) episodes", "hypo_history", ("A2",)),
    Variable("hypos_2plus_this_week", "has had 2 or more low blood sugar episodes in the past week",
             "hypo_history", ("A2",)),
    Variable("severe_past_hypo", "has ever had a severe low (needed someone else's help)", "hypo_history", ("A2",)),
    Variable("night_hypos", "has low blood sugar episodes at night", "hypo_history", ("A2",)),
    Variable("does_not_notice_hypos", "does not reliably notice low blood sugar symptoms", "hypo_history", ("A2",)),
    Variable("recent_reading_below_54", "has had a meter reading below 54 mg/dL recently", "hypo_history", ("A2",)),

    # --- context / medicines ----------------------------------------------------
    Variable("has_diabetes_diagnosis", "has been diagnosed with diabetes", "context",
             ("B1", "B2", "B3", "C1", "C2")),
    Variable("type_1_diabetes", "has type 1 diabetes", "context", ("B1", "B3", "B2")),
    Variable("takes_sglt2", "takes an SGLT2 inhibitor (dapagliflozin, empagliflozin)", "medicine", ("B1", "B3", "B2")),
    Variable("takes_insulin", "takes insulin", "medicine", ("A2",), role="collect"),
    Variable("takes_sulfonylurea", "takes glibenclamide or glimepiride", "medicine", ("A2",), role="collect"),
    Variable("takes_other_diabetes_medicine", "takes another diabetes medicine (e.g. metformin)", "medicine",
             ("A2",), role="collect"),
    Variable("missed_meal", "has missed or delayed a meal", "hypo_context", ("A2",), role="collect"),
    Variable("has_glucagon", "the family already has glucagon at home", "hypo_context", ("A3",), role="collect"),

    # --- blood glucose reading ----------------------------------------------------
    Variable("glucose_reading_available", "a current / most recent blood glucose meter reading is available",
             "reading", ("A1", "B1", "B3", "C1"), nlu_settable=False),
    Variable("has_glucometer", "has a glucometer (blood sugar meter) to check with", "reading", (),
             role="flow"),
    Variable("glucose_unit_unclear", "a typed reading could be mg/dL or mmol/L", "reading", (),
             role="flow", nlu_settable=False),

    # --- scenario B: hyperglycaemia and DKA ---------------------------------------
    Variable("thirst", "increased / extreme thirst", "hyper_symptom", ("B1", "C1")),
    Variable("frequent_urination", "urinating more than usual", "hyper_symptom", ("B1", "C1")),
    Variable("fatigue", "fatigue / feeling very tired", "hyper_symptom", ("B1", "C1")),
    Variable("blurred_vision", "blurred vision", "hyper_symptom", ("B1", "C1")),
    Variable("vomiting", "vomiting / persistent vomiting", "dka_feature", ("B2", "C2")),
    Variable("abdominal_pain", "abdominal / stomach pain", "dka_feature", ("B2", "C2")),
    Variable("breathing_changes", "deep or fast breathing", "dka_feature", ("B2", "C2")),
    Variable("fruity_breath", "fruity-smelling breath", "dka_feature", ("B2",)),
    Variable("unable_to_drink", "unable to drink / cannot keep fluids down", "dka_feature", ("B2", "B3")),
    Variable("known_high_ketones", "high ketone reading (blood >= 3.0 mmol/L or urine >= 2+)", "dka_feature",
             ("B2",)),

    # --- scenario C: possible undiagnosed diabetes ------------------------------
    Variable("weight_loss", "marked unexplained weight loss", "undiagnosed_symptom", ("C1",)),
    Variable("slow_healing_sores", "slow-healing sores", "undiagnosed_symptom", ("C1",)),
    Variable("diarrhoea", "diarrhoea", "undiagnosed_red_flag", ("C2",)),
    Variable("rapid_worsening", "symptoms are rapidly worsening", "undiagnosed_red_flag", ("C2",)),

    # --- scenario D: foot ---------------------------------------------------------
    Variable("foot_problem", "has a foot problem or foot-care question", "foot", ("D1",)),
    Variable("foot_wound", "a wound, cut, sore or ulcer on the foot", "foot_skin", ("D4",)),
    Variable("foot_blister", "a blister on the foot", "foot_skin", ("D4",)),
    Variable("foot_bleeding_callus", "a callus on the foot that is bleeding", "foot_skin", ("D4",)),
    Variable("foot_wound_not_healing_2wk", "a foot wound that has not healed after 2 weeks", "foot_skin", ("D2",)),
    Variable("foot_redness", "redness of the foot", "foot_infection", ("D2",)),
    Variable("foot_swelling", "swelling of the foot", "foot_infection", ("D2",)),
    Variable("foot_warmth", "warmth of the foot", "foot_infection", ("D2",)),
    Variable("foot_discharge", "discharge or pus from the foot", "foot_infection", ("D2", "D3")),
    Variable("foot_odour", "odour / bad smell from the foot", "foot_infection", ("D2",)),
    Variable("foot_crackling", "crackling under the skin of the foot", "foot_escalation", ("D2",)),
    Variable("foot_generally_unwell", "feels generally unwell (with a foot problem)", "foot_escalation", ("D2",)),
    Variable("glucose_suddenly_very_high", "blood glucose has suddenly become very high", "foot_escalation", ("D2",)),
    Variable("foot_redness_spreading",
             "redness spreading rapidly, more than 2 cm from the wound or up the foot", "foot_red_flag", ("D3", "D2")),
    Variable("fever", "fever or chills", "foot_red_flag", ("D3", "D2")),
    Variable("foot_colour_change", "foot looks significantly different in colour from the other foot",
             "foot_red_flag", ("D3",)),
    Variable("foot_temperature_difference", "foot is significantly different in temperature from the other foot",
             "foot_red_flag", ("D3",)),
    Variable("foot_black_or_blue", "black or blue toes or skin / black tissue", "foot_red_flag", ("D3", "D2")),
    Variable("foot_cold_pale_painful", "a suddenly cold, pale or blue, painful foot", "foot_red_flag", ("D3",)),
    Variable("foot_new_severe_pain_numb", "new severe pain in a previously numb foot", "foot_red_flag", ("D3",)),
]

VARIABLES: Dict[str, Variable] = {v.name: v for v in _VARS}

G1_VARIABLES = tuple(v.name for v in _VARS if v.emergency_value is not None)
NLU_VARIABLES = tuple(v.name for v in _VARS if v.nlu_settable)
