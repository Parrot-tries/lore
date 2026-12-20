"""Neglect index, asymmetric easing, dust level."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from lore.clock import Clock, parse_day

CAP_DOWN_PER_DAY = 0.05
CAP_UP_PER_DAY = 0.03
MIN_ELAPSED_DAYS = 1.0 / 24.0


@dataclass(frozen=True)
class NeglectSignals:
    """Raw machine-hygiene signals (no names, no paths)."""

    uptime_days: float
    downloads_old_files: int
    desktop_files: int
    trash_mb: float
    disk_used_fraction: float
    days_since_tidy: float


@dataclass(frozen=True)
class NeglectSample:
    """A normalized, smoothed neglect sample stored in the database."""

    ts: int
    uptime_days: float
    downloads: float
    desktop: float
    trash: float
    disk: float
    tidy_age: float
    index_value: float


def normalize_signals(signals: NeglectSignals) -> dict[str, float]:
    """Normalize each raw signal to [0, 1]."""
    return {
        "uptime": float(np.clip(signals.uptime_days / 30.0, 0.0, 1.0)),
        "downloads": float(np.clip(signals.downloads_old_files / 200.0, 0.0, 1.0)),
        "desktop": float(np.clip(signals.desktop_files / 40.0, 0.0, 1.0)),
        "trash": float(np.clip(signals.trash_mb / 2000.0, 0.0, 1.0)),
        "disk": float(np.clip((signals.disk_used_fraction - 0.70) / 0.25, 0.0, 1.0)),
        "tidy_age": float(np.clip(signals.days_since_tidy / 45.0, 0.0, 1.0)),
    }


def raw_index(signals: NeglectSignals) -> float:
    """Compute the weighted raw neglect index in [0, 1]."""
    n = normalize_signals(signals)
    value = (
        0.20 * n["uptime"]
        + 0.25 * n["downloads"]
        + 0.15 * n["desktop"]
        + 0.10 * n["trash"]
        + 0.10 * n["disk"]
        + 0.20 * n["tidy_age"]
    )
    return float(np.clip(value, 0.0, 1.0))


def ease_neglect(prev: float, raw: float, elapsed_days: float) -> float:
    """Move the smoothed index toward raw, capped per day in each direction."""
    prev = float(np.clip(prev, 0.0, 1.0))
    raw = float(np.clip(raw, 0.0, 1.0))
    days = max(float(elapsed_days), MIN_ELAPSED_DAYS)
    if raw > prev:
        return float(np.clip(prev + min(raw - prev, CAP_UP_PER_DAY * days), 0.0, 1.0))
    return float(np.clip(prev - min(prev - raw, CAP_DOWN_PER_DAY * days), 0.0, 1.0))


def dust_level(days_since_wipe: float, dust_full_days: float) -> float:
    """Return the dust level in [0, 0.65] that grows after a wipe."""
    frac = float(np.clip(days_since_wipe / max(dust_full_days, 1e-6), 0.0, 1.0))
    return float((frac**0.8) * 0.65)


def sample_from_signals(
    signals: NeglectSignals, ts: int, prev_index: float, elapsed_days: float
) -> NeglectSample:
    """Build a smoothed neglect sample from raw signals."""
    n = normalize_signals(signals)
    raw = raw_index(signals)
    eased = ease_neglect(prev_index, raw, elapsed_days)
    return NeglectSample(
        ts=int(ts),
        uptime_days=float(signals.uptime_days),
        downloads=n["downloads"],
        desktop=n["desktop"],
        trash=n["trash"],
        disk=n["disk"],
        tidy_age=n["tidy_age"],
        index_value=eased,
    )


def days_since_first_data(repo: Any, clock: Clock) -> float:
    """Return days since the first stored day, or 0 when there is no data."""
    days: list[str] = repo.list_days()
    if not days:
        return 0.0
    delta = (parse_day(clock.today()) - parse_day(min(days))).days
    return float(max(delta, 0))


def compute_dust_level(
    repo: Any, clock: Clock, dust_full_days: float, until_ts: int | None = None
) -> float:
    """Compute the dust level from the last wipe ritual or the first stored day."""
    ts = int(clock.now()) if until_ts is None else int(until_ts)
    wiped = repo.last_ritual("wipe", until_ts=until_ts)
    if wiped is not None:
        days_since = max((ts - int(wiped)) / 86400.0, 0.0)
    else:
        days_since = min(days_since_first_data(repo, clock), 60.0)
    return dust_level(days_since, dust_full_days)
