"""When a scheduled job is due (ADR 0039)."""

from datetime import UTC, datetime, time

import pytest

from planlayer.domain.schedule import ScheduleError, last_due, next_due, zone

ZURICH = zone("Europe/Zurich")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)  # type: ignore[misc]


def test_daily_in_the_schedule_s_time_zone() -> None:
    now = utc(2027, 3, 10, 7, 0)  # 08:00 in Zurich (CET, UTC+1)
    assert last_due(now, "daily", time(6), ZURICH) == utc(2027, 3, 10, 5, 0)
    assert next_due(now, "daily", time(6), ZURICH) == utc(2027, 3, 11, 5, 0)


def test_due_exactly_now_has_passed() -> None:
    now = utc(2027, 3, 10, 5, 0)
    assert last_due(now, "daily", time(6), ZURICH) == now
    assert next_due(now, "daily", time(6), ZURICH) == utc(2027, 3, 11, 5, 0)


def test_weekdays_skip_the_weekend() -> None:
    monday_early = utc(2027, 3, 15, 4, 0)  # Monday 05:00 in Zurich, before 06:00
    assert last_due(monday_early, "weekdays", time(6), ZURICH) == utc(2027, 3, 12, 5, 0)  # Friday
    friday_late = utc(2027, 3, 12, 20, 0)
    assert next_due(friday_late, "weekdays", time(6), ZURICH) == utc(2027, 3, 15, 5, 0)  # Monday


def test_summer_time() -> None:
    # Summer time (UTC+2): 06:00 in Zurich is 04:00 UTC.
    assert last_due(utc(2027, 7, 1, 12), "daily", time(6), ZURICH) == utc(2027, 7, 1, 4, 0)
    # 28 March 2027 skips 02:00-03:00: 02:30 falls in the hour after, 03:30 summer time.
    assert next_due(utc(2027, 3, 28, 0), "daily", time(2, 30), ZURICH) == utc(2027, 3, 28, 1, 30)


def test_unknown_time_zone() -> None:
    with pytest.raises(ScheduleError, match="unknown time zone"):
        zone("Mars/Olympus")
