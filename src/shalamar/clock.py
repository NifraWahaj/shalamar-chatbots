"""
Time, in one place: when something happened is stored in UTC; a date or clock time a person
sees or sets is in Pakistan time (TIME_ZONE, Asia/Karachi by default).

The machine's own time zone is never used. A server is usually set to UTC and a desktop
to Pakistan time; reading the machine's clock as if it were Pakistan time shifts "today", a
child's date of birth check, a dose reminder or a date told to a family by five hours.

    clock.now()            this moment, in UTC (to store, compare, or add hours to)
    clock.stamp()          this moment as stored: "2025-10-26T07:05:38+00:00"
    clock.today()          today's date in Pakistan
    clock.local(moment)    a stored moment (or ISO text) in Pakistan time, to show
    clock.zone()           Pakistan's time zone, to build a clock time a doctor set
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from shalamar import settings


def zone() -> ZoneInfo:
    return ZoneInfo(settings.get().time_zone)


def now() -> datetime:
    return datetime.now(UTC)


def stamp(moment: datetime | None = None) -> str:
    return (moment or now()).astimezone(UTC).isoformat(timespec="seconds")


def local(moment: datetime | str) -> datetime:
    """A moment in Pakistan time. Stored text without an offset is UTC (as SQLite writes it)."""
    m = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    return (m if m.tzinfo else m.replace(tzinfo=UTC)).astimezone(zone())


def today() -> date:
    return local(now()).date()


def file_stamp() -> str:
    """For a file name (a backup): "20261026-120538", Pakistan time."""
    return f"{local(now()):%Y%m%d-%H%M%S}"
