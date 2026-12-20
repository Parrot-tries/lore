"""Collector protocol, Batch type and the shared activity gate."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


@dataclass
class Batch:
    """Data drained from one collector in one interval."""

    traffic: np.ndarray | None = None
    dwell: np.ndarray | None = None
    clicks: np.ndarray | None = None
    app_seconds: dict[str, float] = field(default_factory=dict)
    active_seconds: float = 0.0

    def merge(self, other: Batch) -> None:
        """Accumulate another batch into this one."""
        if other.traffic is not None:
            self.traffic = (
                other.traffic.astype(np.uint64)
                if self.traffic is None
                else self.traffic.astype(np.uint64) + other.traffic
            ).astype(np.uint32)
        if other.dwell is not None:
            self.dwell = (
                other.dwell.astype(np.uint64)
                if self.dwell is None
                else self.dwell.astype(np.uint64) + other.dwell
            ).astype(np.uint32)
        if other.clicks is not None:
            self.clicks = (
                other.clicks.astype(np.uint64)
                if self.clicks is None
                else self.clicks.astype(np.uint64) + other.clicks
            ).astype(np.uint32)
        for category, seconds in other.app_seconds.items():
            self.app_seconds[category] = self.app_seconds.get(category, 0.0) + float(seconds)
        self.active_seconds += float(other.active_seconds)


class Collector(Protocol):
    """A source of monitoring data for the daemon."""

    name: str

    def available(self) -> tuple[bool, str]:
        """Return (ok, reason if not)."""
        ...

    def start(self) -> None:
        """Start collecting."""
        ...

    def stop(self) -> None:
        """Stop collecting."""
        ...

    def drain(self) -> Batch:
        """Return accumulated data and reset the accumulator."""
        ...


class ActivityGate:
    """Shared last-activity timestamp so app polling can pause while away."""

    def __init__(self) -> None:
        self.last_active_ts: float = 0.0

    def touch(self, ts: float) -> None:
        """Record user activity at a timestamp."""
        self.last_active_ts = float(ts)

    def is_active(self, now: float, idle_seconds: float) -> bool:
        """Return True when activity happened within idle_seconds of now."""
        if self.last_active_ts <= 0.0:
            return False
        return (float(now) - self.last_active_ts) <= float(idle_seconds)
