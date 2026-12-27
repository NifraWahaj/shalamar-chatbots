"""
Confidence weighting: how far an answer can be relied on, given how it
was obtained.

    uv run pytest tests/features/test_confidence.py

The point is that identical clinical answers are NOT equally trustworthy.
"The child cannot drink" is a parent reporting what they saw. "45 breaths
per minute" is a parent performing a timed count explained to them in one
message. The guideline treats both as fact; a caregiver-facing tool should
not.

These assert the mechanism, not the numbers - the values themselves are
declared assumptions in the rules file, meant to be replaced by measured
ones. What must hold is the ordering and the propagation.
"""

from shalamar_paediatrics.rules.engine import Engine

e = Engine()
LOW = e.confidence_map["low_threshold"]

BASE = {
    "age_months": 36,
    "unable_to_drink": False,
    "vomits_everything": False,
    "convulsions": False,
    "lethargic_or_unconscious": False,
    "cough_or_difficult_breathing": True,
    "stridor": False,
    "diarrhoea": False,
    "fever": False,
    "ear_problem": False,
}


def find(result, name):
    return next((f for f in result.findings if f.name == name), None)


def test_confidence(check):

    # no sources supplied -> unchanged behaviour for existing callers
    r = e.classify({**BASE, "chest_indrawing": True})
    check("no sources means full confidence", find(r, "PNEUMONIA").confidence, 1.0)

    # a coached technique is trusted less than a plain observation
    coached = e.classify(
        {**BASE, "chest_indrawing": False, "breaths_per_minute": 45},
        {"breaths_per_minute": "asked", "age_months": "asked"},
    )
    observed = e.classify({**BASE, "unable_to_drink": True}, {"unable_to_drink": "asked", "age_months": "asked"})
    c_conf = find(coached, "PNEUMONIA").confidence
    o_conf = find(observed, "VERY_SEVERE_DISEASE").confidence
    check("coached count scores below plain observation", c_conf < o_conf, True)
    check("coached finding falls under the low threshold", c_conf < LOW, True)
    check("observed finding does not", o_conf >= LOW, True)

    # the weakening sign is named, so it can be re-checked
    check("weak sign is identified", find(coached, "PNEUMONIA").weak_signs, ["breaths_per_minute"])

    # AND takes the weakest link, not the average
    both = e.classify(
        {
            "age_months": 18,
            "diarrhoea": True,
            "unable_to_drink": False,
            "vomits_everything": False,
            "convulsions": False,
            "lethargic_or_unconscious": False,
            "sunken_eyes": False,
            "not_drinking_or_drinking_poorly": True,
            "skin_pinch_very_slow": True,
            "cough_or_difficult_breathing": False,
            "fever": False,
            "ear_problem": False,
        },
        {
            "diarrhoea": "asked",
            "not_drinking_or_drinking_poorly": "asked",
            "skin_pinch_very_slow": "asked",
            "sunken_eyes": "asked",
            "age_months": "asked",
        },
    )
    sev = find(both, "SEVERE_DEHYDRATION")
    check("two coached signs stay at the weaker value", sev.confidence, e.confidence_map["asked_coached"])
    check(
        "both weak signs are named",
        sorted(sev.weak_signs),
        ["not_drinking_or_drinking_poorly", "skin_pinch_very_slow"],
    )

    # confidence must never alter the classification itself
    with_src = e.classify({**BASE, "chest_indrawing": True}, {"chest_indrawing": "asked"})
    without = e.classify({**BASE, "chest_indrawing": True})
    check("confidence does not change the tier", with_src.colour, without.colour)
