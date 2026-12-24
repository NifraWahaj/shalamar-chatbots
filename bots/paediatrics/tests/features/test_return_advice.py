"""
What a family is told when they are not being sent in.

    uv run pytest tests/features/test_return_advice.py

A child assessed as safe at home was previously told that and nothing
else. IMCI pairs every home-care outcome with the signs that should bring
the family back, and a follow-up interval if the child is not improving.

The property that matters most is the negative one: a family already
being sent to hospital does not get a list of reasons to come back later.
"""

from shalamar_paediatrics.rules import checkin_plan
from shalamar_paediatrics.rules.engine import Engine
from shalamar_paediatrics.wording.results import home_care, return_advice

e = Engine()
WELL = {
    "age_months": 36,
    "unable_to_drink": False,
    "vomits_everything": False,
    "convulsions": False,
    "lethargic_or_unconscious": False,
    "oedema_both_feet": False,
    "palms_pale": False,
    "cough_or_difficult_breathing": False,
    "diarrhoea": False,
    "fever": False,
    "ear_problem": False,
}
COUGH = {
    **WELL,
    "cough_or_difficult_breathing": True,
    "recurrent_wheeze": False,
    "stridor": False,
    "chest_indrawing": False,
    "breaths_per_minute": 20,
    "cough_duration_days": 2,
}
PNEUMONIA = {**COUGH, "chest_indrawing": True}
URGENT = {**WELL, "unable_to_drink": True}
DIARRHOEA = {
    **WELL,
    "diarrhoea": True,
    "diarrhoea_duration_days": 2,
    "blood_in_stool": False,
    "lethargic_or_unconscious": False,
    "restless_irritable": False,
    "sunken_eyes": False,
    "not_drinking_or_drinking_poorly": False,
    "drinking_eagerly_thirsty": False,
    "skin_pinch_slow": False,
    "skin_pinch_very_slow": False,
}
EAR = {**WELL, "ear_problem": True, "tender_swelling_behind_ear": False, "ear_pain": True}


def test_return_advice(check):

    home = return_advice(e.classify(COUGH), e)
    check("home care gets the come-back list", bool(home["advice"] and home["advice"]["signs"]), True)
    check(
        "cough or cold: Shalamar's 72 hours only (booklet's 5 days is 'if not improving')",
        home["follow_up"]["lines"],
        ["If your child is not better within 72 hours, bring them to Shalamar to be seen."],
    )

    facility = return_advice(e.classify(PNEUMONIA), e)
    check("seen-today also gets the come-back list", bool(facility["advice"]), True)
    check(
        "pneumonia: 72 hours, plus the booklet's planned check-up after 3 days",
        facility["follow_up"]["lines"][1:],
        ["Please bring your child back to Shalamar for a check-up after 3 days, even if they are better."],
    )

    urgent = return_advice(e.classify(URGENT), e)
    check("urgent referral gets NO come-back list", urgent["advice"], None)
    check("urgent referral gets NO follow-up", urgent["follow_up"], None)

    # The booklet's own list (p.29), tailored: cough lines only with a cough,
    # diarrhoea lines only with diarrhoea, and nothing the booklet does not say.
    base = ["is not able to drink or breastfeed", "becomes sicker", "develops a fever"]
    check("any sick child: the booklet's three signs", home["advice"]["signs"][:3], base)
    check(
        "cough adds fast and difficult breathing",
        home["advice"]["signs"][3:],
        ["has fast breathing", "has difficult breathing"],
    )
    d = return_advice(e.classify(DIARRHOEA), e)["advice"]["signs"]
    check(
        "diarrhoea adds blood in stool and drinking poorly, not breathing",
        d[3:],
        ["has blood in the stool", "is drinking poorly"],
    )
    every = " ".join(home["advice"]["signs"] + d)
    check(
        "nothing outside the booklet ('more worried', 'will not settle')",
        "worried" in every or "settle" in every,
        False,
    )

    # Home-care steps from the booklet's treatment pages.
    plan_a = home_care(e.classify(DIARRHOEA), e, DIARRHOEA)
    check(
        "no dehydration gets Plan A (extra fluid, ORS)",
        bool(plan_a) and any("ORS" in x for x in plan_a["steps"]),
        True,
    )
    throat = home_care(e.classify(COUGH), e, dict(COUGH, age_months=14))
    check(
        "cough or cold under 2 years gets the safe remedy (breast milk)",
        bool(throat) and "breast milk" in " ".join(throat["steps"]),
        True,
    )
    older = home_care(e.classify(COUGH), e, dict(COUGH, age_months=36))
    check(
        "from 2 years: no breastfeeding step (the booklet's only safe remedy is breast milk)",
        " ".join((older or {}).get("steps", [])).count("breast"),
        0,
    )
    pain_only = home_care(e.classify(EAR), e, EAR)
    check("ear pain without discharge: no wicking", pain_only, None)
    wet = {**EAR, "ear_discharge": True, "ear_discharge_days": 3}
    wick = home_care(e.classify(wet), e, wet)
    check("ear discharge: dry the ear by wicking", bool(wick) and "wick" in " ".join(wick["steps"]), True)
    check("emergency gets no home steps", home_care(e.classify(URGENT), e, URGENT), None)

    # A planned booklet check-up after 72 hours is still told (anaemia, day 14),
    # but the chatbot itself checks in within 72 hours.

    pale = {**WELL, "palms_pale": True, "palms_very_pale": False}
    lines = return_advice(e.classify(pale), e)["follow_up"]["lines"]
    check("anaemia: also told the day-14 check-up", "check-up on day 14" in " ".join(lines), True)
    check("anaemia: the chatbot checks in after 3 days, not 14", checkin_plan.plan(e, e.classify(pale))[0], 3)
    check(
        "diarrhoea: 72 hours, no fixed check-up (booklet: only if not improving)",
        len(return_advice(e.classify(DIARRHOEA), e)["follow_up"]["lines"]),
        1,
    )

    # Without an engine the caller gets nothing rather than a crash.
    none = return_advice(e.classify(COUGH), None)
    check("no engine supplied is handled", none["advice"], None)

    # No recommendation should send a family anywhere but Shalamar.
    actions = " ".join(t["action"].lower() for t in e.tiers.values())
    check(
        "no tier mentions a BHU or another hospital",
        any(w in actions for w in ("bhu", "nearest", "another")),
        False,
    )
