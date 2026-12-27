"""When a scheduled job is due (ADR 0039): every day or on weekdays, at a time of day in a time
zone. Pure functions over aware datetimes; the scheduler compares the latest due time with the
one it last claimed."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from planlayer.texts import tr

Days = Literal["daily", "weekdays"]
DAYS: tuple[Days, ...] = ("daily", "weekdays")


class ScheduleError(ValueError):
    """A schedule that can't be kept, e.g. an unknown time zone."""


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ScheduleError(tr("unknown time zone {name}", name=name)) from None


def _runs_on(d: date, days: Days) -> bool:
    return days == "daily" or d.weekday() < 5


def _at(d: date, at: time, tz: ZoneInfo) -> datetime:
    """``at`` on day ``d`` in ``tz``, in UTC. A time the clock skips when summer time begins
    falls in the hour after; a time it passes twice when it ends is its first pass. In UTC,
    because Python compares two datetimes of the same zone by their wall clock."""
    return datetime.combine(d, at, tzinfo=tz).astimezone(UTC)


def last_due(now: datetime, days: Days, at: time, tz: ZoneInfo) -> datetime:
    """The latest time at or before ``now`` the job was due."""
    today = now.astimezone(tz).date()
    for back in range(8):
        d = today - timedelta(days=back)
        if _runs_on(d, days) and (due := _at(d, at, tz)) <= now:
            return due
    raise AssertionError("a week always has a weekday")


def next_due(now: datetime, days: Days, at: time, tz: ZoneInfo) -> datetime:
    """The first time after ``now`` the job is due."""
    today = now.astimezone(tz).date()
    for ahead in range(8):
        d = today + timedelta(days=ahead)
        if _runs_on(d, days) and (due := _at(d, at, tz)) > now:
            return due
    raise AssertionError("a week always has a weekday")
