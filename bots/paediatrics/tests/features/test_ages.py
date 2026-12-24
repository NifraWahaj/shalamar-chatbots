"""
Age parsing, which is the number the whole assessment pivots on.

    uv run pytest tests/features/test_ages.py

Regression cover for a real bug: "6-week-old" was read as 6 months, putting
a newborn into the wrong algorithm. The range check then compounded it, as
[2, 59] months rejected the correct answer (1.4) as an implausible typo -
so the young-infant safe default could never fire from a typed age.
"""

import pytest

from shalamar_paediatrics.reading.ages import parse_age

CASES = [
    # (input, expected months, expected ambiguous)
    ("6 weeks", 1.38, False),
    ("6-week-old", 1.38, False),
    ("10 days old", 0.33, False),
    ("8 months", 8, False),
    ("8-month-old", 8, False),
    ("18m", 18, False),
    ("14 mahine", 14, False),
    ("3 years", 36, False),
    ("2y", 24, False),
    ("2.5 years", 30, False),
    ("1 year 6 months", 18, False),
    ("she is about 14 months now", 14, False),
    # bare numbers: months when years would be out of scope anyway
    ("45", 45, False),
    ("18", 18, False),
    # bare numbers small enough to mean either - must not be guessed
    ("1", 1, True),
    ("3", 3, True),
    ("5", 5, True),
    # nothing to read
    ("no idea", None, False),
    ("", None, False),
]


@pytest.mark.parametrize(("text", "months", "ambiguous"), CASES, ids=[repr(c[0]) for c in CASES])
def test_age(text, months, ambiguous):
    age = parse_age(text)
    if months is None:
        assert age.months is None
    else:
        assert age.months == pytest.approx(months, abs=0.05)
    assert age.ambiguous == ambiguous
