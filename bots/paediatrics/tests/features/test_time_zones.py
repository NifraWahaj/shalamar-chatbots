"""Time zones: stored moments are UTC; dates and clock times people see or set are Pakistan time.

    uv run pytest tests/features/test_time_zones.py

The machine's own time zone must never matter: the same code on a server set to UTC and on a
machine set to Pakistan time must give the same dates. Each check runs at 01:30 on 26 Oct in
Pakistan, which is still 25 Oct in UTC, with the process set to each zone in turn.
"""

import re
import time
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from shalamar import clock, medicine
from shalamar.settings import Settings
from shalamar_paediatrics.description import REMINDERS
from shalamar_paediatrics.staff import registration
from shalamar_paediatrics.wording.results import _day

ROOT = Path(__file__).resolve().parents[4]  # the project folder
NIGHT = datetime(2025, 10, 25, 20, 30, tzinfo=UTC)  # 26 Oct 2025, 01:30 in Pakistan


@pytest.fixture(params=["UTC", "Asia/Karachi"], ids=["machine in UTC", "machine in Pakistan time"])
def machine_zone(request, monkeypatch):
    """The process's own time zone set to each in turn, and the clock stopped at NIGHT."""
    monkeypatch.setenv("TZ", request.param)
    time.tzset()
    monkeypatch.setattr(clock, "now", lambda: NIGHT)
    yield request.param
    monkeypatch.undo()
    time.tzset()


def test_dates_are_pakistan_dates_whatever_the_machine(check, machine_zone):
    check("today is Pakistan's date", clock.today(), date(2025, 10, 26))
    check("a stored moment is shown on Pakistan's date", _day(NIGHT), "26 Oct 2025")
    check("stored text without an offset is read as UTC", clock.local("2025-10-25 20:30:00").hour, 1)
    check("what is stored stays UTC", clock.stamp(), "2025-10-25T20:30:00+00:00")
    clean, problems = registration._child_problems([{"name": "Hina", "dob": "2025-10-26"}])
    check("a baby born today (in Pakistan) is not 'born in the future'", (problems, len(clean)), ([], 1))


def test_dose_times_are_pakistan_clock_times(check, machine_zone):
    due = medicine.schedule(REMINDERS, date(2025, 10, 27), 1, ["08:00"], "dose", NIGHT)
    check("a dose at 08:00 in Pakistan is stored as 03:00 UTC", due[0]["due_at"], "2025-10-27T03:00:00+00:00")


def test_the_time_zone_is_a_checked_setting(check, monkeypatch):
    monkeypatch.setenv("TIME_ZONE", "Asia/Lahore")
    with pytest.raises(ValidationError, match="no such time zone"):
        Settings()
    monkeypatch.delenv("TIME_ZONE")
    check("Pakistan by default", Settings().time_zone, "Asia/Karachi")


# The machine's clock read as if it were Pakistan time, in any form.
LOCAL_TIME = re.compile(r"datetime\.now\(\)|date\.today\(\)|datetime\.today\(\)|\.astimezone\(\)|'now'")


def test_nothing_reads_the_machines_time_zone(check):
    found = [
        f"{p.relative_to(ROOT)}:{n}"
        for folder in ("src/shalamar", "tools")
        for p in sorted((ROOT / folder).rglob("*.py"))
        if p.name != "clock.py"
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if LOCAL_TIME.search(line)
    ]
    check("every date and time goes through shalamar.clock", found, [])
