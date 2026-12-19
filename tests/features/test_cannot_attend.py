"""A family sent in that says it cannot come.

    uv run pytest tests/features/test_cannot_attend.py

guide as far as the guideline guides, and no further.
So what is checked here is mostly what must NOT happen - a family being
told nothing, a fresh assessment started at them, a drug named, the
urgency softened - plus that each classification gets the booklet's own
caregiver steps and no one else's.
"""

import re

from helpers import CH, e, run_to_outcome

from shalamar.conversation import (
    CANNOT_ATTEND,
    Conversation,
    _cannot_attend,
    cannot_attend_text,
)
from shalamar.store import SQLiteStore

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
    "other_worry": False,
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
DANGER = {**WELL, "unable_to_drink": True}

# Anything a caregiver must never be told by this assistant.
FORBIDDEN = re.compile(
    r"amoxicillin|ampicillin|gentamicin|antibiotic|paracetamol|"
    r"diazepam|artesunate|quinine|ciprofloxacin|zinc|\bmg\b|"
    r"injection|nasogastric|pneumonia|dehydration|dysentery",
    re.I,
)


def test_cannot_attend(check, tmp_path):

    # --- recognising it ------------------------------------------------
    for phrase in [
        "I can't get there",
        "we cannot come today",
        "cant go",
        "unable to bring her",
        "no transport",
        "it's too far",
        CANNOT_ATTEND,
    ]:
        check(f"{phrase!r} is recognised", _cannot_attend(phrase), True)
    for phrase in ["ok", "thanks", "she has a cough", "can I give her water", "going now", "yes"]:
        check(f"{phrase!r} is not", _cannot_attend(phrase), False)

    # --- the text, per outcome -----------------------------------------
    home = cannot_attend_text(e.classify(COUGH), e)
    check("home care gets nothing - it was not sent in", home, None)

    urgent = cannot_attend_text(e.classify(DANGER), e)
    check(
        "urgent starts with the ambulance",
        urgent.startswith("- Call 1122"),
        True,
    )
    check("urgent gives 1122", "1122" in urgent, True)
    check("danger sign gets the low-blood-sugar steps", "sugar water" in urgent, True)
    check("danger sign gets keep warm", "Keep your child warm" in urgent, True)
    # By age: the booklet lists breastfeeding up to 2 years only (p.26).
    young = cannot_attend_text(e.classify(DANGER), e, dict(DANGER, age_months=14))
    older = cannot_attend_text(e.classify(DANGER), e, DANGER)  # 36 months
    check("under 2 years: breastfeeding is in the steps", "breastfeed" in young, True)
    check("3 years: no breastfeeding at all", "breastfeed" in older, False)
    check(
        "3 years: milk or sugar water, only if able to swallow",
        ("30 to 50 ml" in older, "sugar water" in older, "only if your child can swallow" in older),
        (True, True, True),
    )
    check("urgent names no drug or condition", FORBIDDEN.search(urgent) is None, True)

    today = cannot_attend_text(e.classify(PNEUMONIA), e)
    check("seen-today still says it needs to be seen", today.startswith("Your child still needs to be seen"), True)
    check("seen-today gets fluids", "extra fluids" in today, True)
    check("seen-today without diarrhoea gets no diarrhoea steps", "loose stool" in today, False)
    check("seen-today without a danger sign gets no sugar water", "sugar water" in today, False)
    check("seen-today names no drug or condition", FORBIDDEN.search(today) is None, True)

    # Every line in the rulebook section cites the booklet.
    block = e.rules["cannot_attend"]
    items = [i for tier in ("pink", "yellow") for i in block[tier]["all"]]
    items += [i for tier in ("pink", "yellow") for lst in block[tier]["by_classification"].values() for i in lst]
    items += [i for tier in ("pink", "yellow") for i in block[tier].get("closing", [])]
    check("every line cites an IMNCI page", all(i.get("source", "").startswith("IMNCI p.") for i in items), True)
    names = {c["name"] for m in e.modules for c in m["classifications"]}
    keys = {k for tier in ("pink", "yellow") for k in block[tier]["by_classification"]}
    check("every classification named exists", keys - names, set())

    # --- in a real conversation ----------------------------------------
    conv = Conversation(e, SQLiteStore(tmp_path / "cannot_attend.db"), require_enrolment=False)

    out = run_to_outcome(
        conv,
        "u1",
        {
            "cough_or_difficult_breathing": True,
            "recurrent_wheeze": False,
            "chest_indrawing": True,
            "breaths_per_minute": 30,
            "cough_duration_days": 2,
        },
    )
    offers = [
        x for x in out if x.kind == "question" and [o["id"] for o in x.data.get("options", [])] == [CANNOT_ATTEND]
    ]
    check("seen-today outcome is followed by the offer", len(offers), 1)
    check(
        "the offer comes straight after the result",
        out[[x.kind for x in out].index("result") + 1] is offers[0],
        True,
    )

    out = conv.handle(CH, "u1", CANNOT_ATTEND)
    check("tapping it gives the guidance", [x.kind for x in out], ["advice"])
    check(
        "and not a fresh assessment",
        conv.store.get_conversation(CH, "u1")["stage"] in ("done", "immunisation", "profile_offer"),
        True,
    )
    out = conv.handle(CH, "u1", "we really can't come, it's too far")
    check("typed words give the same", out[0].kind if out else None, "advice")

    out = run_to_outcome(conv, "u2", {})
    check("home-care outcome has no offer", any(CANNOT_ATTEND in str(x.data) for x in out), False)

    out = run_to_outcome(conv, "u3", {"unable_to_drink": True})
    check("urgent outcome is followed by the offer", out[-1].kind, "question")
    out = conv.handle(CH, "u3", "no transport")
    check("urgent guidance has sugar water", "sugar water" in (out[0].text if out else ""), True)

    import json as _json

    advice = _json.dumps(e.rules["cannot_attend"]) + _json.dumps(e.rules["emergency"]["extra"])
    check("never points to another hospital", "nearest" in advice.lower(), False)


def test_typed_in_urdu_and_roman_urdu(check):
    """Found on a phone test: typing the Urdu button's own words was not understood."""
    from shalamar.answers import _cannot_attend

    for words in ("وہاں نہیں پہنچ سکتے", "ہم نہیں آ سکتے", "nahi pohanch sakte", "nahin aa sakti"):
        check(f"understood: {words}", _cannot_attend(words), True)
    check("a plain no is not", _cannot_attend("nahi"), False)
