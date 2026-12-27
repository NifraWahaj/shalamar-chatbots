"""
Feeding advice by age with every home-care or seen-today result (IMNCI p.26): only breast
milk under 6 months, keep breastfeeding up to 2 years. Never with an emergency.

    uv run pytest tests/features/test_breastfeeding.py
"""

from helpers import e

from shalamar_paediatrics.wording.results import home_care


def steps(facts):
    result = e.classify(facts)
    care = home_care(result, e, facts)
    return " ".join(care["steps"]) if care else ""


def well(age):
    return {"age_months": age, **{s: False for s, spec in e.signs.items() if spec["type"] == "bool"}}


def test_breastfeeding(check):
    check("4 months: only breast milk", "Give only breast milk" in steps(well(4)), True)
    check("10 months: keep breastfeeding", "Keep breastfeeding" in steps(well(10)), True)
    check("10 months: not told only breast milk", "only breast milk" in steps(well(10)), False)
    check("3 years: no breastfeeding advice", "breastfeed" in steps(well(36)).lower(), False)
    check("never with an emergency", steps(well(10) | {"convulsions": True}), "")


def test_with_diarrhoea_the_feeding_line_does_not_forbid_the_water_plan_a_gives(check):
    # Plan A (p.18) gives a breastfed baby ORS or clean water: "no other food or water" would
    # contradict it in the same result.
    said = steps(well(4) | {"diarrhoea": True, "diarrhoea_days": 2})
    check("Plan A's ORS or clean water", "ORS or clean water" in said, True)
    check("not told no water", "no other food or water" in said, False)
    check("still told to breastfeed only, apart from that", "Apart from the ORS or water" in said, True)
