"""
The temperature is asked, kept and shown in degrees Fahrenheit. A reading typed in Celsius
(45 or under, or with a C) is converted.

    uv run pytest tests/features/test_fahrenheit.py
"""

from helpers import e

from shalamar import decision_trace, fhir
from shalamar.conversation import _OutOfRange, parse_answer

SPEC = e.signs["temperature_f"]


def test_fahrenheit(check):
    check("the question asks for °F", "°F" in SPEC["question"], True)
    check("the fever question gives the 99.5 °F cut-off", "99.5 °F" in e.signs["fever"]["question"], True)
    check("100.4 is kept as it is", parse_answer(SPEC, "100.4"), (100.4, True))
    check("100.4F too", parse_answer(SPEC, "100.4F"), (100.4, True))
    check("38.2 is Celsius, converted", parse_answer(SPEC, "38.2"), (100.8, True))
    check("37.5 C is the cut-off, 99.5 °F", parse_answer(SPEC, "37.5 C"), (99.5, True))
    # Refused, and said to be out of range rather than unreadable: the parent did send a number
    # (tests/features/test_out_of_range.py).
    check("an impossible reading is refused", parse_answer(SPEC, "120"), (_OutOfRange(120.0), False))
    check("no thermometer is not measured", parse_answer(SPEC, "no"), (None, True))
    check("staff see the unit", decision_trace._answer_word(SPEC, 100.8), "100.8 °F")
    check("FHIR uses the UCUM code for °F", fhir.LOINC["temperature_f"][2], "[degF]")


def test_temperature_is_asked_after_fever(check, tmp_path):
    from helpers import CH, run_to_outcome

    from shalamar.conversation import Conversation
    from shalamar.store import SQLiteStore

    store = SQLiteStore(tmp_path / "t.db")
    conv = Conversation(e, store, require_enrolment=False)
    run_to_outcome(conv, "a", {"fever": True, "temperature_f": 101.2})
    aid = store.get_conversation(CH, "a")["assessment_id"]
    check("fever yes: the temperature is asked and kept in °F", conv._facts(aid).get("temperature_f"), 101.2)
