"""Approved clinical rules, written as data.

SOURCE: docs/clinical_logic_approved_rev2.xlsx - "Clinical Triage Rules -
Approved for Diabetes WhatsApp Triage Chatbot", Revision 2, 25 October 2026.
Prepared by Kashaf Gohar; clinical review and approval Dr Hafeeza Naz.

One approved rule can have several numeric or timeframe bands (for example B3
has three glucose bands). Each band is its own engine rule so that every band
is separately triggered, audited and tested; `source_rule` names the approved
row it comes from. Where the approved text had to be interpreted to become
executable, the interpretation is written next to the rule and listed as an
open question in docs/CLINICAL_RULES.md.

G2 (medicine doses), G3 (no diagnosis) and G4 (uncertainty) are not tier rules:
they live in safety/global_rules.py, safety/output_guard.py and
safety/uncertainty.py. G1 is a tier rule and is defined here.

Glucose thresholds are the clinician's, in mg/dL, compared through Glucose():
  <54 (Level 2 low), <70 (Level 1 low), 200-299, >=250, >250, 250-300, >300,
  >=300, >=400 or meter "HI".
"""

from dataclasses import dataclass
from typing import Dict, Tuple

from .logic import AllOf, Always, AnyOf, Expr, Gated, Glucose, Not, Var, any_of
from .tiers import EMERGENCY, HOME, ROUTINE, URGENT


# --- glucose bands (approved thresholds, mg/dL) -----------------------------------

GLUCOSE_BELOW_70 = Glucose("<", 70)            # A1 Level 1
GLUCOSE_BELOW_54 = Glucose("<", 54)            # A1 Level 2, A2 24-48 h
GLUCOSE_70_OR_MORE = Glucose(">=", 70)         # a reading that is not low
GLUCOSE_200_OR_MORE = Glucose(">=", 200)       # C1 "random reading of 200-299"
GLUCOSE_BELOW_300 = Glucose("<", 300)
GLUCOSE_250_OR_MORE = Glucose(">=", 250)       # B3 lowest band
GLUCOSE_ABOVE_250 = Glucose(">", 250)          # ketone question: "glucose above 250"
GLUCOSE_300_OR_LESS = Glucose("<=", 300)       # B3 "250-300"
GLUCOSE_ABOVE_300 = Glucose(">", 300)          # B3 ">300"
GLUCOSE_300_OR_MORE = Glucose(">=", 300)       # C1 ">=300"
GLUCOSE_BELOW_400 = Glucose("<", 400)
GLUCOSE_400_OR_MORE = Glucose(">=", 400)       # B3 ">=400 or HI"


# --- global safety (G1 / A3) ------------------------------------------------------

GATE_FAILED = Not(Var("awake_answering_swallowing"))  # "Is the person awake, answering you and able to swallow?" -> No
G1_FEATURES = AnyOf(
    Var("unconscious"), Var("seizure"), Var("cannot_be_woken"), Not(Var("responding_normally")),
    Var("unable_to_swallow"), Var("very_drowsy"), GATE_FAILED,
)
A3_FEATURES = AnyOf(Var("unconscious"), Var("seizure"), Var("unable_to_swallow"),
                    Not(Var("responding_normally")), GATE_FAILED)
GATE_OK = AllOf(Var("awake_answering_swallowing"), Not(Var("unable_to_swallow")))


# --- scenario A: hypoglycaemia ----------------------------------------------------

# A1: "shaky, hungry, sweaty, mildly confused"
HYPO_SYMPTOMS = any_of("shaking", "sweating", "hunger", "confused_or_drowsy")
# a reading below 70 starts the hypo pathway even with no symptoms; hypo-type
# symptoms count unless a reading shows the sugar is not low
A_ACTIVE = AnyOf(GLUCOSE_BELOW_70, AllOf(HYPO_SYMPTOMS, Not(GLUCOSE_70_OR_MORE)))
A1_ESCALATION = AnyOf(GLUCOSE_BELOW_54, Var("hypo_treated_3x_still_low"), Var("hypo_symptoms_worsening"))
# A2: "recurrent episodes, any past severe (Level 3) hypo, night hypos, or does
# not reliably notice symptoms"
A2_FEATURES = any_of("recurrent_hypos", "hypos_2plus_this_week", "severe_past_hypo", "night_hypos",
                     "does_not_notice_hypos")


# --- scenario B: DKA and severe hyperglycaemia -------------------------------------

HAS_DIAGNOSIS = Var("has_diabetes_diagnosis")
NO_DIAGNOSIS = Not(Var("has_diabetes_diagnosis"))
HYPER_SYMPTOMS = any_of("thirst", "fatigue", "frequent_urination", "blurred_vision")
B2_FEATURES = any_of("vomiting", "abdominal_pain", "breathing_changes", "fruity_breath", "unable_to_drink")
UNWELL = AnyOf(HYPO_SYMPTOMS, HYPER_SYMPTOMS, B2_FEATURES)

# "Ask about ketones in type 1 diabetes, in SGLT2-inhibitor users, and in anyone
# who is unwell with glucose above 250 mg/dL" (B1 / B3 action)
KETONE_CHECK_INDICATED = AnyOf(
    AllOf(HAS_DIAGNOSIS, AnyOf(Var("type_1_diabetes"), Var("takes_sglt2")),
          AnyOf(HYPER_SYMPTOMS, GLUCOSE_250_OR_MORE)),
    AllOf(UNWELL, GLUCOSE_ABOVE_250),
)
# "high ketone reading = blood ketones >= 3.0 mmol/L OR urine ketones >= 2+".
# deliberately independent of glucose (euglycaemic DKA with SGLT2 inhibitors)
KETONES_HIGH = Gated(KETONE_CHECK_INDICATED, Var("known_high_ketones"))

# confusion / drowsiness is shared with the hypo symptom list. it counts as a
# B2 feature when it cannot be a low: with hyperglycaemia symptoms, with a
# reading of 70 or more ("drowsiness ... at any reading -> Tier 3", B3), or in a
# person without a diabetes diagnosis (B2 undiagnosed clause)
CONFUSION_AS_B2 = AllOf(Var("confused_or_drowsy"), AnyOf(HYPER_SYMPTOMS, GLUCOSE_70_OR_MORE, NO_DIAGNOSIS))

B_ACTIVE = AnyOf(AllOf(HAS_DIAGNOSIS, AnyOf(HYPER_SYMPTOMS, GLUCOSE_250_OR_MORE)),
                 B2_FEATURES, Var("known_high_ketones"), CONFUSION_AS_B2)


# --- scenario C: possible undiagnosed diabetes ------------------------------------

C_SYMPTOMS = any_of("thirst", "frequent_urination", "hunger", "fatigue", "blurred_vision",
                    "weight_loss", "slow_healing_sores")
C_RED_FLAGS = any_of("rapid_worsening", "vomiting", "diarrhoea", "abdominal_pain",
                     "confused_or_drowsy", "breathing_changes")
C_ACTIVE = AllOf(NO_DIAGNOSIS, AnyOf(C_SYMPTOMS, GLUCOSE_200_OR_MORE))


# --- scenario D: foot ------------------------------------------------------------

SKIN_BREAK = any_of("foot_wound", "foot_blister", "foot_bleeding_callus", "foot_wound_not_healing_2wk")
INFECTION_SIGNS = any_of("foot_redness", "foot_swelling", "foot_warmth", "foot_discharge", "foot_odour")
D3_FOOT_SIGNS = any_of("foot_redness_spreading", "foot_colour_change", "foot_temperature_difference",
                       "foot_black_or_blue", "foot_cold_pale_painful", "foot_new_severe_pain_numb")
FOOT_CONTEXT = AnyOf(Var("foot_problem"), SKIN_BREAK, INFECTION_SIGNS, D3_FOOT_SIGNS)
# D3 "fever" and "pus with fever": fever counts only together with a foot problem
D3_SIGNS = AnyOf(D3_FOOT_SIGNS, AllOf(FOOT_CONTEXT, Var("fever")))
D2_TIER3_SIGNS = any_of("foot_crackling", "foot_generally_unwell", "glucose_suddenly_very_high")


# --- scenarios -------------------------------------------------------------------

@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    active_when: Expr
    note: str = ""


SCENARIOS: Dict[str, Scenario] = {
    s.id: s for s in [
        Scenario("G", "Global override", Always()),
        Scenario("A", "Hypoglycaemia", A_ACTIVE,
                 "a reading below 70 mg/dL, or hypo-type symptoms unless a reading of 70 or more is known"),
        Scenario("B", "DKA and severe hyperglycaemia", B_ACTIVE,
                 "known diabetes with hyperglycaemia symptoms or a reading of 250 or more; any B2 feature; "
                 "a high ketone reading; or confusion that cannot be a low"),
        Scenario("C", "Possible undiagnosed diabetes", C_ACTIVE,
                 "no diabetes diagnosis and a C1 symptom or a reading of 200 or more"),
        Scenario("D", "Foot problems", Var("foot_problem"),
                 "a foot problem is reported; a foot sign volunteered in free text marks it too"),
    ]
}


# --- rules -----------------------------------------------------------------------

@dataclass(frozen=True)
class Rule:
    id: str
    source_rule: str            # approved spreadsheet row
    scenario: str
    tier: int
    criteria: Expr
    reason_code: str
    timeframe: str              # where / when, for the audit
    approved_criteria: str
    interpretation: str = ""
    collect: Tuple[str, ...] = ()     # "Also ask ..." - collected, never changes a tier
    supersedes: Tuple[str, ...] = ()  # a more specific band of the same approved rule
    approved: bool = True


RULES: Tuple[Rule, ...] = (
    # ---- global -------------------------------------------------------------
    Rule(
        id="G1", source_rule="G1", scenario="G", tier=EMERGENCY, criteria=G1_FEATURES,
        reason_code="global_emergency_override",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="Any mention, at any point, of: unconsciousness; seizure/fit; \"can't wake up\"; "
                          "\"not responding\"; unable to swallow; or very drowsy / can't stay awake. Urdu and "
                          "Roman-Urdu phrases recognised.",
        interpretation="A 'No' to the A1 gate question (awake, answering and able to swallow) is treated as "
                       "a G1 feature, as the approved A1 action says ('If no -> Tier 3 (rules A3 / G1)').",
    ),

    # ---- scenario A ---------------------------------------------------------
    Rule(
        id="A3", source_rule="A3", scenario="A", tier=EMERGENCY,
        criteria=AllOf(AnyOf(HYPO_SYMPTOMS, GLUCOSE_BELOW_70), A3_FEATURES),
        reason_code="severe_hypoglycaemia_features",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="Loss of consciousness, seizure/fit, unable to swallow safely, or not responding "
                          "normally.",
        interpretation="Scoped to hypo-type symptoms or a reading below 70. The same features without them "
                       "are caught by G1 (also Tier 3); only the wording differs (A3 adds the glucagon "
                       "follow-up).",
        collect=("has_glucagon",),
    ),
    Rule(
        id="A1-U", source_rule="A1", scenario="A", tier=URGENT,
        criteria=AllOf(A_ACTIVE, GATE_OK, A1_ESCALATION),
        reason_code="hypoglycaemia_needs_doctor_review",
        timeframe="treat now; doctor review same day to 48 h (diabetes clinic / medical OPD)",
        approved_criteria="A1 escalates to Tier 2-URGENT (doctor review) if: glucose <54 mg/dL; glucose still "
                          "<70 mg/dL after 3 treatment cycles; or symptoms are worsening.",
        interpretation="Destination and timeframe come from the Tier 2-URGENT definition (same day to 48 h; "
                       "diabetes clinic or medical OPD, as for A2).",
        supersedes=("A1",),
    ),
    Rule(
        id="A2-48H", source_rule="A2", scenario="A", tier=URGENT,
        criteria=AnyOf(Var("hypos_2plus_this_week"),
                       AllOf(A2_FEATURES, AnyOf(GLUCOSE_BELOW_54, Var("recent_reading_below_54")))),
        reason_code="recurrent_hypoglycaemia_review_24_48h",
        timeframe="diabetes clinic / medical OPD within 24-48 h",
        approved_criteria="Within 24-48 hours if there are 2 or more episodes in a week, or any reading "
                          "<54 mg/dL.",
        interpretation="'Any reading <54' counts the current reading or a recent one reported by the patient, "
                       "together with an A2 feature.",
        collect=("takes_insulin", "takes_sulfonylurea", "takes_sglt2", "takes_other_diabetes_medicine",
                 "missed_meal"),
        supersedes=("A2",),
    ),
    Rule(
        id="A2", source_rule="A2", scenario="A", tier=URGENT, criteria=A2_FEATURES,
        reason_code="recurrent_or_unrecognised_hypoglycaemia",
        timeframe="diabetes clinic / medical OPD within 1 week (not a BHU)",
        approved_criteria="Recurrent hypoglycaemic episodes, any past severe (Level 3) hypo, night hypos, or "
                          "the person does not reliably notice symptoms.",
        collect=("takes_insulin", "takes_sulfonylurea", "takes_sglt2", "takes_other_diabetes_medicine",
                 "missed_meal"),
    ),
    Rule(
        id="A1", source_rule="A1", scenario="A", tier=HOME, criteria=AllOf(A_ACTIVE, GATE_OK),
        reason_code="hypoglycaemia_home_treatment",
        timeframe="treat at home now (15 g fast sugar, recheck at 15 min, up to 3 times)",
        approved_criteria="Mild/moderate hypoglycaemia symptoms AND awake, answering and able to swallow. "
                          "With a glucometer: <70 mg/dL treat. Without a glucometer: treat on symptoms.",
        interpretation="A reading below 70 mg/dL starts this rule even when no symptoms are reported, and "
                       "hypo-type symptoms do not start it when a reading of 70 or more is known.",
    ),

    # ---- scenario B ---------------------------------------------------------
    Rule(
        id="B2", source_rule="B2", scenario="B", tier=EMERGENCY,
        criteria=AnyOf(B2_FEATURES, KETONES_HIGH, CONFUSION_AS_B2),
        reason_code="possible_diabetes_emergency_dka_features",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="Persistent vomiting, abdominal pain, fruity-smelling breath, deep/fast breathing, "
                          "confusion or drowsiness, a high ketone reading (blood >=3.0 mmol/L or urine >=2+), or "
                          "any DKA-type symptom in a person with no diabetes diagnosis. Must NOT require a high "
                          "glucose reading.",
        interpretation="(1) Any reported vomiting counts (the more urgent reading of 'persistent'). "
                       "(2) 'Inability to drink' is included because B1 and B3 name it as a B2 feature. "
                       "(3) Confusion counts when it cannot be a low (see CONFUSION_AS_B2). "
                       "(4) Ketones are asked only where the clinician said to ask; a volunteered high "
                       "reading always counts.",
    ),
    Rule(
        id="B3-SAMEDAY", source_rule="B3", scenario="B", tier=URGENT,
        criteria=AllOf(HAS_DIAGNOSIS, GLUCOSE_400_OR_MORE),
        reason_code="hyperglycaemia_reading_400_or_hi",
        timeframe="see a doctor the same day (diabetes clinic / medical OPD)",
        approved_criteria=">=400 mg/dL, or the meter reads \"HI\" -> Tier 2-URGENT: same day.",
        interpretation="Applies to the reading with or without symptoms.",
    ),
    Rule(
        id="B3-24H", source_rule="B3", scenario="B", tier=URGENT,
        criteria=AllOf(HAS_DIAGNOSIS, GLUCOSE_ABOVE_300, GLUCOSE_BELOW_400),
        reason_code="hyperglycaemia_reading_above_300",
        timeframe="see a doctor within 24 hours (diabetes clinic / medical OPD)",
        approved_criteria=">300 mg/dL on 2 readings at least 4 hours apart -> Tier 2-URGENT: within 24 hours.",
        interpretation="A single reading of 301-399 is placed in this band: no lower band covers it and G4 "
                       "says to default to the higher-urgency tier.",
    ),
    Rule(
        id="B3-ROUTINE", source_rule="B3", scenario="B", tier=ROUTINE,
        criteria=AllOf(HAS_DIAGNOSIS, GLUCOSE_250_OR_MORE, GLUCOSE_300_OR_LESS),
        reason_code="hyperglycaemia_reading_250_300",
        timeframe="see a doctor within 1 week (diabetes clinic / medical OPD)",
        approved_criteria="250-300 mg/dL with symptoms only -> Tier 2 (routine): see a doctor within 1 week.",
        interpretation="'Symptoms only' is read as 'no B2 emergency feature'; the band also applies to a "
                       "reading with no symptoms so a concerning reading is never dismissed.",
    ),
    Rule(
        id="B1", source_rule="B1", scenario="B", tier=ROUTINE,
        criteria=AllOf(HAS_DIAGNOSIS, HYPER_SYMPTOMS, Not(GLUCOSE_250_OR_MORE),
                       Not(any_of("vomiting", "breathing_changes", "confused_or_drowsy"))),
        reason_code="isolated_hyperglycaemia_symptoms",
        timeframe="review within 1 week (diabetes clinic / medical OPD)",
        approved_criteria="Isolated hyperglycaemia symptoms only (thirst, fatigue, frequent urination, blurred "
                          "vision); no vomiting, breathing changes, drowsiness or confusion. Covers the case "
                          "where no meter reading is available.",
        interpretation="Also used when a reading is available but below 250 mg/dL, because B3 defines no band "
                       "there; otherwise the presentation would be unclassified. Applied to people with a "
                       "diabetes diagnosis; without one, C1 applies.",
    ),

    # ---- scenario C ---------------------------------------------------------
    Rule(
        id="C2", source_rule="C2", scenario="C", tier=EMERGENCY,
        criteria=AllOf(NO_DIAGNOSIS, C_SYMPTOMS, C_RED_FLAGS),
        reason_code="possible_undiagnosed_diabetes_with_red_flags",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="Any of the symptoms in rule C1 plus rapid worsening, vomiting/diarrhoea, stomach "
                          "pain, drowsiness/confusion, or fast/deep breathing.",
    ),
    Rule(
        id="C1-U", source_rule="C1", scenario="C", tier=URGENT,
        criteria=AllOf(NO_DIAGNOSIS, AnyOf(AllOf(Var("weight_loss"), any_of("thirst", "frequent_urination")),
                                           GLUCOSE_300_OR_MORE)),
        reason_code="possible_undiagnosed_diabetes_test_within_24h",
        timeframe="diabetes test within 24 hours",
        approved_criteria="Tier 2-URGENT (test within 24 hours) if: marked unexplained weight loss with thirst "
                          "or frequent urination, especially in a younger or lean adult; or a home or family "
                          "meter reading >=300 mg/dL.",
        interpretation="'Especially in a younger or lean adult' is a qualifier, not a requirement. The reading "
                       "band applies with or without symptoms.",
        supersedes=("C1", "C1-FEWDAYS"),
    ),
    Rule(
        id="C1-FEWDAYS", source_rule="C1", scenario="C", tier=ROUTINE,
        criteria=AllOf(NO_DIAGNOSIS, GLUCOSE_200_OR_MORE, GLUCOSE_BELOW_300),
        reason_code="possible_undiagnosed_diabetes_test_within_days",
        timeframe="diabetes test within a few days",
        approved_criteria="A random reading of 200-299 mg/dL with symptoms -> test within a few days.",
        interpretation="Kept at Tier 2 (the approved text gives a timeframe but no tier). Applied to the "
                       "reading with or without symptoms.",
        supersedes=("C1",),
    ),
    Rule(
        id="C1", source_rule="C1", scenario="C", tier=ROUTINE,
        criteria=AllOf(NO_DIAGNOSIS, C_SYMPTOMS, Not(C_RED_FLAGS)),
        reason_code="possible_undiagnosed_diabetes",
        timeframe="diabetes test (fasting glucose or HbA1c) within 1 week",
        approved_criteria="Increased thirst / urination / hunger, fatigue, blurred vision, unexplained weight "
                          "loss, slow-healing sores - with no red-flag symptoms present.",
    ),

    # ---- scenario D ---------------------------------------------------------
    Rule(
        id="D3", source_rule="D3", scenario="D", tier=EMERGENCY, criteria=D3_SIGNS,
        reason_code="foot_emergency_signs",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="Rapidly spreading redness; fever; the foot looks significantly different in colour "
                          "or temperature from the other foot; black or blue toes or skin; a suddenly cold, pale "
                          "or blue, painful foot; pus with fever; new severe pain in a previously numb foot.",
        interpretation="Fever counts together with a foot problem (fever alone is outside scenario D).",
    ),
    Rule(
        id="D2-ESC", source_rule="D2", scenario="D", tier=EMERGENCY,
        criteria=AllOf(INFECTION_SIGNS, D2_TIER3_SIGNS),
        reason_code="foot_infection_with_tier3_signs",
        timeframe="now - Rescue 1122 / nearest emergency",
        approved_criteria="D2 escalates to Tier 3 if: redness spreading >2 cm from the wound or up the foot; "
                          "fever or chills; black tissue; crackling under the skin; generally unwell or glucose "
                          "suddenly very high.",
        interpretation="Spreading redness, fever and black tissue are D3 signs already; this rule adds the "
                       "remaining three. 'Glucose suddenly very high' is the patient's report (no number set).",
    ),
    Rule(
        id="D2-SAMEDAY", source_rule="D2", scenario="D", tier=URGENT, criteria=INFECTION_SIGNS,
        reason_code="foot_signs_of_infection_same_day",
        timeframe="same day - diabetic foot clinic / hospital OPD with surgical cover (not a BHU)",
        approved_criteria="Signs suggestive of infection in a diabetic foot: redness, swelling, warmth, "
                          "discharge or odour -> same-day review.",
    ),
    Rule(
        id="D2-48H", source_rule="D2", scenario="D", tier=URGENT,
        criteria=AllOf(Var("foot_wound_not_healing_2wk"), Not(INFECTION_SIGNS)),
        reason_code="foot_wound_not_healing_48h",
        timeframe="within 48 h - diabetic foot clinic / hospital OPD with surgical cover",
        approved_criteria="Wound not healing after 2 weeks with no signs of infection -> review within 48 hours.",
        supersedes=("D4",),
    ),
    Rule(
        id="D4", source_rule="D4", scenario="D", tier=URGENT, criteria=AllOf(SKIN_BREAK, Not(INFECTION_SIGNS)),
        reason_code="foot_skin_break",
        timeframe="trained foot-care professional within 24-48 h",
        approved_criteria="Any wound, blister, cut, ulcer, bleeding callus or other skin break on the foot - "
                          "even one that looks stable - with no signs of infection and none of the D3 red flags.",
    ),
    Rule(
        id="D1", source_rule="D1", scenario="D", tier=HOME,
        criteria=AllOf(Var("foot_problem"), Not(SKIN_BREAK), Not(INFECTION_SIGNS), Not(D3_SIGNS)),
        reason_code="foot_intact_skin_self_care",
        timeframe="daily foot self-care at home",
        approved_criteria="INTACT SKIN ONLY: general foot discomfort, dry skin, callus without bleeding, and "
                          "routine foot-care questions.",
    ),
)

RULES_BY_ID: Dict[str, Rule] = {r.id: r for r in RULES}

# order used only to pick which rule's wording is shown first when several
# rules of the SAME tier fire (the most time-critical first). it never changes
# the tier: the tier is always the highest one triggered.
MESSAGE_PRECEDENCE = (
    "A3", "B2", "C2", "D2-ESC", "D3", "G1",
    "A1-U", "B3-SAMEDAY", "D2-SAMEDAY", "C1-U", "B3-24H", "A2-48H", "D2-48H", "D4", "A2",
    "C1-FEWDAYS", "B3-ROUTINE", "B1", "C1",
    "A1", "D1",
)
