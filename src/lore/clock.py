"""Time helpers: injectable clock and local-date arithmetic."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    """Source of current time and local dates."""

    def now(self) -> float:
        """Epoch seconds UTC."""
        ...

    def today(self) -> str:
        """Local date as ISO YYYY-MM-DD."""
        ...

    def day_of(self, ts: float) -> str:
        """Local date as ISO YYYY-MM-DD for a timestamp."""
        ...


class SystemClock:
    """Clock backed by the operating system, using local time by default."""

    def __init__(self, tz_offset_hours: float | None = None) -> None:
        self._tz = (
            timezone(timedelta(hours=tz_offset_hours)) if tz_offset_hours is not None else None
        )

    def now(self) -> float:
        """Return the current epoch seconds."""
        return time.time()

    def day_of(self, ts: float) -> str:
        """Return the local date for a timestamp."""
        if self._tz is None:
            return time.strftime("%Y-%m-%d", time.localtime(ts))
        return datetime.fromtimestamp(ts, self._tz).strftime("%Y-%m-%d")

    def today(self) -> str:
        """Return the local date today."""
        return self.day_of(self.now())


class FakeClock:
    """Deterministic clock for tests, the demo simulator and timelapses."""

    def __init__(self, start: float, tz_offset_hours: float = 0.0) -> None:
        self._now = float(start)
        self._tz = timezone(timedelta(hours=tz_offset_hours))

    def now(self) -> float:
        """Return the fake current epoch seconds."""
        return self._now

    def advance(self, seconds: float) -> None:
        """Move the clock forward."""
        self._now += float(seconds)

    def set(self, ts: float) -> None:
        """Set the clock to a timestamp."""
        self._now = float(ts)

    def day_of(self, ts: float) -> str:
        """Return the fake local date for a timestamp."""
        return datetime.fromtimestamp(ts, self._tz).strftime("%Y-%m-%d")

    def today(self) -> str:
        """Return the fake local date today."""
        return self.day_of(self._now)


def parse_day(day: str) -> date:
    """Parse an ISO date string."""
    return date.fromisoformat(day)


def day_diff(earlier: str, later: str) -> int:
    """Return calendar days from earlier to later."""
    return (parse_day(later) - parse_day(earlier)).days


def shift_day(day: str, delta_days: int) -> str:
    """Return an ISO date moved by delta_days."""
    return (parse_day(day) + timedelta(days=delta_days)).isoformat()


def day_end_ts(day: str, tz_offset_hours: float = 0.0) -> int:
    """Return the epoch seconds of the last second of a local day."""
    tz = timezone(timedelta(hours=tz_offset_hours))
    start = datetime(
        date.fromisoformat(day).year,
        date.fromisoformat(day).month,
        date.fromisoformat(day).day,
        tzinfo=tz,
    )
    return int((start + timedelta(days=1)).timestamp()) - 1
