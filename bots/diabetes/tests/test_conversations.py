"""End-to-end patient journeys through the orchestrator (what the web demo and WhatsApp do).

Covers the journeys asked for: normal cases, emergencies, overlapping conditions,
high and low readings, concerning readings with no symptoms, missing readings,
unclear units and uncertain answers.
"""

import re

from conftest import Chat, SAFE_OPENING

DIAGNOSED = (["yes"],)  # "Have you ever been diagnosed with diabetes?"


def text_of(c) -> str:
    return "\n".join(m for r in [c.last] for m in r["messages"])


def all_text(c) -> str:
    return "\n".join(m for rec in c.session.audit for m in rec["patient_messages"])


# --- normal / home management -------------------------------------------------

def test_hypo_with_meter_gets_treatment_steps_before_the_remaining_questions():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["shaking", "sweating"], *DIAGNOSED, ["yes"])
    assert c.qid == "glucose_value"
    c.say("62")
    # the treatment steps arrive straight away, then the escalation question
    msgs = "\n".join(c.last["messages"])
    assert "62 mg/dL" in msgs and "15 g of fast-acting sugar" in msgs and "half a glass of water" in msgs
    assert "Avoid chocolate, biscuits or fatty food" in msgs and "after 15 minutes" in msgs
    assert c.qid == "hypo_escalation"
    c.answer(["none"], ["rare"], ["none"])
    assert c.tier == 1 and c.decision["rule_id"] == "A1"
    final = text_of(c)
    assert "Keep following the low-sugar steps" in final
    assert "still below 70 mg/dL after 3 treatments" in final and "Rescue 1122" in final


def test_hypo_without_meter_treats_on_symptoms():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["sweating"], *DIAGNOSED, ["no"])
    msgs = all_text(c)
    assert "15 g of fast-acting sugar" in msgs and "how you feel" in msgs
    c.answer(["none"], ["rare"], ["none"])
    assert c.decision["rule_id"] == "A1"


def test_nothing_wrong_gets_a_clear_ending():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["none"], *DIAGNOSED, ["yes"])
    c.say("130")
    assert c.last["question"] is None and c.decision["reason_code"] == "no_matching_rule"
    assert "haven't found any of the warning signs" in text_of(c)


def test_intact_foot_gets_the_full_foot_care_advice():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["foot_problem"], *DIAGNOSED, ["no"], ["none"], ["none"], ["none"])
    assert c.decision["rule_id"] == "D1" and c.tier == 1
    t = text_of(c)
    for phrase in ("mirror", "between the toes", "barefoot", "inside your shoes", "cut corns",
                   "hot-water bottles", "doesn't hurt"):
        assert phrase in t, phrase


# --- concerning readings, with and without symptoms --------------------------------

def test_400_with_no_symptoms_is_same_day_not_dismissed():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["none"], *DIAGNOSED, ["yes"])
    c.say("400")
    c.answer(["takes_other_diabetes_medicine"], ["type2"])
    assert c.decision["rule_id"] == "B3-SAMEDAY" and c.tier == 3
    t = text_of(c)
    assert "See a doctor today" in t and "400 mg/dL" in t and "rather than a BHU" in t


def test_meter_hi_button():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"], ["hi"])
    assert c.qid == "ketones"  # unwell and above 250
    c.answer(["not_checked"])
    assert c.decision["rule_id"] == "B3-SAMEDAY" and "HI" in text_of(c)


def test_low_reading_with_no_symptoms_still_gets_hypo_treatment():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["none"], *DIAGNOSED, ["yes"])
    c.say("65")
    assert "15 g of fast-acting sugar" in text_of(c)


def test_meter_lo_is_urgent_with_treatment_now():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["shaking"], *DIAGNOSED, ["yes"], ["lo"])
    assert c.decision["rule_id"] == "A1-U" and c.tier == 3
    assert "meter shows LO" in all_text(c) and "today if you can, and within 48 hours at most" in all_text(c)


def test_volunteered_reading_in_the_first_message():
    c = Chat()
    c.say("my sugar is 450 and I'm very thirsty and vomiting")
    assert c.tier == 4 and c.decision["rule_id"] == "B2"
    assert "450 mg/dL" in all_text(c) and "Rescue 1122" in all_text(c)


# --- missing / unclear readings ------------------------------------------------------

def test_unitless_small_number_asks_for_the_unit():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"])
    c.say("25")
    assert c.qid == "glucose_unit" and "25" in c.last["question"]["text"]
    c.answer(["mmol_l"])
    assert "25 mmol/L (about 450 mg/dL)" in all_text(c)


def test_unit_not_known_uses_the_no_meter_route():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"])
    c.say("25")
    c.answer(["not_sure"])
    assert "won't use that number" in all_text(c)
    assert c.session.state.get("glucose_reading_available").value == "false"
    c.answer(["none"], ["type2"])
    assert c.decision["rule_id"] == "B1"


def test_unreadable_reading_is_reasked_once_then_dropped_safely():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"])
    c.say("about normal I think")
    assert c.qid == "glucose_value" and c.last["question"]["text"].startswith("Sorry, I couldn't read")
    c.say("no idea")
    assert "go by the symptoms instead" in all_text(c)
    assert c.session.state.get("glucose_reading_available").value == "false"


def test_cannot_check_now():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"], ["cannot_check"])
    assert "go by the symptoms" in all_text(c)


# --- emergencies -------------------------------------------------------------------------

def test_cannot_wake_is_immediate_emergency_with_waiting_instructions():
    c = Chat()
    c.say("he won't wake up")
    assert c.tier == 4 and c.asked == []
    t = text_of(c)
    assert "Call Rescue 1122 or go to the nearest emergency now" in t
    assert "Do NOT put food, drink or sugar" in t and "recovery position" in t and "Stay with them" in t
    assert "999" not in t


def test_gate_no_is_emergency():
    c = Chat()
    c.say("")
    c.answer(["no"])
    assert c.tier == 4


def test_a3_glucagon_mentioned_only_if_the_family_has_it():
    c = Chat()
    c.say("I am shaky and sweaty and she passed out")
    assert c.tier == 4 and c.qid == "glucagon"
    assert "glucagon" not in "\n".join(c.last["messages"]).lower()
    c.answer(["yes"])
    assert "glucagon" in text_of(c).lower() and c.tier == 4
    c2 = Chat("b")
    c2.say("I am shaky and sweaty and she passed out")
    c2.answer(["no"])
    assert "glucagon" not in text_of(c2).lower()


def test_type1_with_high_urine_ketones_is_emergency_at_a_modest_reading():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["yes"])
    c.say("180")
    c.answer(["none"], ["type1"], ["urine_high"])
    assert c.decision["rule_id"] == "B2" and c.tier == 4


def test_undiagnosed_with_red_flag_is_framed_as_possible_diabetes_emergency():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], ["no"])
    assert c.qid == "glucose_access"
    c.answer(["no"])
    assert c.qid == "c_red_flags"  # emergency-level question before the urgent-level weight question
    c.answer(["rapid_worsening"])
    assert c.tier == 4 and c.decision["rule_id"] == "C2"
    assert "not just diabetes starting" in text_of(c)


def test_roman_urdu_caregiver_phrases_escalate():
    for msg in ("ammi behosh ho gayi hain", "abbu ko daura para hai", "woh nigal nahi sakti",
                "uth nahi raha", "bohat neend aa rahi hai"):
        c = Chat(msg)
        c.say(msg)
        assert c.tier == 4, msg


def test_urdu_script_phrases_escalate():
    for msg in ("وہ بے ہوش ہیں", "وہ نگل نہیں سکتی", "جواب نہیں دے رہی"):
        c = Chat(msg)
        c.say(msg)
        assert c.tier == 4, msg


# --- overlapping conditions ----------------------------------------------------------------

def test_hypo_and_foot_wound_both_get_complete_advice():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["sweating", "foot_problem"], *DIAGNOSED, ["yes"])
    c.say("60")
    assert "15 g of fast-acting sugar" in text_of(c)  # treatment now, before the foot questions
    c.answer(["none"], ["none"], ["foot_blister"])
    # once the blister sets an urgent review, hypo questions that cannot change it are skipped
    assert c.asked[-3:] == ["foot_red_flags", "foot_infection", "foot_skin"]
    assert c.tier == 3 and c.decision["rule_id"] == "D4"
    msgs = c.last["messages"]
    assert msgs[0].startswith("*Have the foot checked by a trained foot-care professional within 24-48 hours.*")
    t = text_of(c)
    assert "Keep following the low-sugar steps" in t  # the hypo first aid is kept as an action
    assert "You can manage this at home" not in t     # but never as a second outcome
    assert "redness spreads" in t and "can't be woken" in t  # both safety nets


def test_infected_foot_and_high_reading_same_day():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["foot_problem"], *DIAGNOSED, ["yes"])
    c.say("420")
    c.answer(["none"], ["type2"])  # decides whether ketones need asking (reading above 250)
    assert c.qid == "foot_red_flags"
    c.answer(["none"], ["foot_redness", "foot_swelling"], ["none"])
    assert c.tier == 3 and c.decision["rule_id"] == "B3-SAMEDAY"
    decision = c.last["messages"][0]
    # one decision (today); the foot is added to the same visit, not given its own outcome
    assert decision.startswith("*See a doctor today.*")
    assert "At the same visit, also get checked" in decision and "the foot (redness" in decision
    assert "Get the foot checked today" not in text_of(c)


def test_recurrent_hypos_collects_medicines_and_meals_and_tells_patient_to_mention_them():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["sweating", "hunger"], *DIAGNOSED, ["no"], ["none"], ["2plus_week"])
    assert c.qid == "medicines"
    c.answer(["takes_insulin", "takes_sulfonylurea"], ["yes"])
    assert c.decision["rule_id"] == "A2-48H" and c.tier == 3
    t = text_of(c)
    assert "within 24-48 hours" in t and "not a BHU" in t
    assert "insulin, glibenclamide or glimepiride" in t and "meal was missed" in t


# --- uncertainty (G4) --------------------------------------------------------------------

def test_not_sure_twice_on_the_gate_defaults_to_emergency():
    c = Chat()
    c.say("")
    c.answer(["not_sure"])
    assert c.qid == "safety_gate"
    c.answer(["not_sure"])
    assert c.tier == 4 and c.decision["via"] == "G4_unresolvable" and c.decision["needs_clinician_review"]
    assert "more urgent advice" in text_of(c)


def test_not_sure_about_hypo_escalation_defaults_to_urgent_review():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["shaking"], *DIAGNOSED, ["yes"])
    c.say("62")
    c.answer(["not_sure"], ["not_sure"])
    assert c.tier == 3 and c.decision["via"] == "G4_unresolvable"


# --- conversation mechanics ------------------------------------------------------------------

def test_answer_change_re_evaluates():
    c = Chat()
    c.say("I'm very thirsty. No, I'm not vomiting.")
    c.answer(*SAFE_OPENING)
    assert c.qid == "symptom_screen"
    c.say("Actually, I vomited twice")
    assert c.tier == 4 and c.decision["rule_id"] == "B2"
    change = [ch for ch in c.session.audit[-1]["state_changes"] if ch["variable"] == "vomiting"][0]
    assert change["previous"] == "false" and change["new"] == "true"


def test_decision_changes_after_it_was_given():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["thirst"], *DIAGNOSED, ["no"], ["none"], ["type2"])
    assert c.tier == 2
    c.say("now I have started vomiting")
    assert c.tier == 4 and any("That changes my advice" in m for m in c.last["messages"])


def test_same_decision_is_not_repeated_in_full():
    c = Chat()
    c.say("I can't swallow")
    c.say("ok thanks")
    assert c.tier == 4 and any("same as above" in m for m in c.last["messages"])


def test_dose_request_gets_the_approved_safety_message_and_triage_continues():
    c = Chat()
    c.say("")
    c.answer(["yes"])
    c.say("how much insulin should I take?")
    t = text_of(c)
    assert "Please discuss dose changes with your doctor" in t
    assert "do not stop your insulin when you are ill" in t.lower()
    assert c.qid == "safety_events"  # the dose question is not counted as an unclear answer
    assert not c.session.history.is_clarification("safety_events")


def test_restart_clears_state_but_keeps_audit():
    c = Chat()
    c.say("I can't swallow")
    c.say("restart")
    assert c.decision is None and c.qid == "safety_gate" and c.session.state.glucose is None
    assert len(c.session.audit) == 2


def test_patient_messages_never_expose_internals():
    c = Chat()
    c.say("")
    c.answer(*SAFE_OPENING, ["sweating", "foot_problem"], *DIAGNOSED, ["yes"])
    c.say("60")
    while c.qid:
        q = c.last["question"]
        c.pick("none" if any(o["id"] == "none" for o in q["options"]) else q["options"][0]["id"])
    t = all_text(c)
    assert not re.search(r"\b[ABCDG][1-4]\b", t)
    assert not re.search(r"(?i)\btier\b|pending|triggered|reason_code|=\s*true", t)


def test_audit_record_has_required_fields():
    c = Chat()
    c.say("my sugar is 300")
    rec = c.session.audit[-1]
    for key in ("message", "extracted_facts", "state_changes", "rules_evaluated", "question_selected",
                "decision", "reading_update", "glucose_reading", "current_tier_label"):
        assert key in rec
    assert rec["glucose_reading"]["mg_dl"] == 300 and rec["reading_update"]["action"] == "record"
    assert rec["question_selected"]["question_id"] == "safety_gate"


def test_duplicate_message_ids_are_ignored():
    from triage_bot.orchestrator import UserInput
    c = Chat()
    c.o.handle("w", UserInput(text="I'm shaking", message_id="m1"))
    r = c.o.handle("w", UserInput(text="I'm shaking", message_id="m1"))
    assert r.get("duplicate") and c.o.store.get("w").turn == 1
