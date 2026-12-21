"""Deterministic glucose reading parser (readings/glucose.py)."""

import pytest

from triage_bot.readings.glucose import extract_from_free_text, parse_reading, with_unit


@pytest.mark.parametrize("text,mg", [
    ("145", 145), ("145 mg/dl", 145), ("145mg/dL", 145), ("420", 420), ("8.1 mmol", 145.8), ("8.1 mmol/L", 145.8),
    ("3.0 mmol/l", 54), ("34", 34), ("650", 650), ("  95 ", 95),
])
def test_values_and_units(text, mg):
    r = parse_reading(text)
    assert r.status == "reading" and abs(r.reading.mg_dl - mg) < 0.2


@pytest.mark.parametrize("text,kind", [("HI", "HI"), ("hi", "HI"), ("meter shows HI", "HI"), ("LO", "LO"),
                                       ("it says lo", "LO")])
def test_meter_hi_lo(text, kind):
    assert parse_reading(text).reading.kind == kind


@pytest.mark.parametrize("text", ["25", "5.6", "12", "33"])
def test_unitless_small_numbers_ask_for_the_unit(text):
    r = parse_reading(text)
    assert r.status == "needs_unit" and r.value == float(text)


@pytest.mark.parametrize("text", ["0", "-5", "120/80", "5000", "120 and 140", "5 mmol 90 mg"])
def test_impossible_or_ambiguous_entries_are_not_guessed(text):
    assert parse_reading(text).status in ("invalid", "none")


def test_out_of_meter_range_is_kept_and_flagged():
    hi = parse_reading("700").reading
    lo = parse_reading("15 mg/dl").reading
    assert hi.out_of_meter_range and hi.mg_dl == 700
    assert lo.out_of_meter_range and lo.mg_dl == 15


def test_with_unit_completes_a_pending_number():
    assert with_unit(25, "mmol/L").mg_dl == 450
    assert with_unit(25, "mg/dL").mg_dl == 25


@pytest.mark.parametrize("text,mg", [("my sugar is 420", 420), ("sugar 300 hai", 300), ("glucose was 8.5 mmol", 153),
                                     ("my reading is 62 mg/dl", 62), ("BSR 250", 250)])
def test_free_text_readings(text, mg):
    r = extract_from_free_text(text)
    assert r.status == "reading" and abs(r.reading.mg_dl - mg) < 1


@pytest.mark.parametrize("text", ["I had sugar 3 times", "took 4 teaspoons of sugar", "I am 45 years old",
                                  "sugar in 15 minutes"])
def test_free_text_numbers_that_are_not_readings(text):
    assert extract_from_free_text(text).status == "none"


def test_free_text_meter_hi():
    assert extract_from_free_text("the meter shows HI").reading.kind == "HI"
