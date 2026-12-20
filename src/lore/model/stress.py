"""Stress event state machine with hysteresis and healing progress."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from lore.config import StressConfig


@dataclass(frozen=True)
class StressEvent:
    """One crack: opened by a stress source, healed later or still open."""

    id: int
    key: str
    kind: str
    severity: float
    opened_at: int
    healed_at: int | None
    seed: int
    geometry: dict[str, Any]


@dataclass(frozen=True)
class KeyState:
    """Per-source hysteresis state. open_event_id == -1 means open, id pending."""

    key: str = ""
    open_event_id: int | None = None
    max_severity: float = 0.0
    consecutive_high: int = 0
    consecutive_low: int = 0


@dataclass(frozen=True)
class OpenEvent:
    """Instruction to open a new event."""

    severity: float


@dataclass(frozen=True)
class UpdateSeverity:
    """Instruction to raise the stored severity of the open event."""

    severity: float


@dataclass(frozen=True)
class HealEvent:
    """Instruction to heal the open event."""


Action = OpenEvent | UpdateSeverity | HealEvent


def step(state: KeyState, severity: float, cfg: StressConfig) -> tuple[KeyState, Action | None]:
    """Advance one source by one reading and return the next state and action."""
    sev = float(np.clip(severity, 0.0, 1.0))
    if state.open_event_id is None:
        high = state.consecutive_high + 1 if sev >= cfg.open_threshold else 0
        if high >= cfg.confirm_polls:
            fresh = KeyState(
                key=state.key,
                open_event_id=-1,
                max_severity=sev,
                consecutive_high=0,
                consecutive_low=0,
            )
            return fresh, OpenEvent(sev)
        return replace(state, consecutive_high=high, consecutive_low=0), None

    if sev >= cfg.close_threshold:
        if sev > state.max_severity:
            return (
                replace(state, max_severity=sev, consecutive_low=0, consecutive_high=0),
                UpdateSeverity(sev),
            )
        return replace(state, consecutive_low=0, consecutive_high=0), None

    low = state.consecutive_low + 1
    if low >= cfg.confirm_polls:
        return (
            replace(
                state,
                open_event_id=None,
                max_severity=0.0,
                consecutive_low=0,
                consecutive_high=0,
            ),
            HealEvent(),
        )
    return replace(state, consecutive_low=low), None


def heal_progress(event: StressEvent, now: float, heal_days: float) -> float:
    """Return how much of the crack is filled with gold at time now (0..1)."""
    if event.healed_at is None:
        return 0.0
    if now < event.healed_at:
        return 0.0
    if heal_days <= 0:
        return 1.0
    elapsed = (now - event.healed_at) / (heal_days * 86400.0)
    return float(np.clip(elapsed, 0.0, 1.0))
