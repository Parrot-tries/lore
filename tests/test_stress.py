"""Stress state machine hysteresis, healing progress and event state."""

from __future__ import annotations

import math

from lore.config import StressConfig
from lore.model.stress import (
    HealEvent,
    KeyState,
    OpenEvent,
    StressEvent,
    UpdateSeverity,
    heal_progress,
    step,
)

CFG = StressConfig(open_threshold=0.35, close_threshold=0.15, confirm_polls=2)


def _event(healed_at: int | None, severity: float = 0.7) -> StressEvent:
    return StressEvent(
        id=1,
        key="disk",
        kind="disk",
        severity=severity,
        opened_at=1000,
        healed_at=healed_at,
        seed=42,
        geometry={"branches": [], "length_total": 0.0},
    )


def test_single_high_reading_does_not_open() -> None:
    state, action = step(KeyState(key="disk"), 0.8, CFG)
    assert action is None
    assert state.consecutive_high == 1
    assert state.open_event_id is None


def test_confirm_polls_open_event() -> None:
    state, action = step(KeyState(key="disk"), 0.8, CFG)
    assert action is None
    state, action = step(state, 0.5, CFG)
    assert isinstance(action, OpenEvent)
    assert action.severity == 0.5
    assert state.open_event_id == -1
    assert state.max_severity == 0.5


def test_flapping_input_does_not_open() -> None:
    state = KeyState(key="disk")
    for severity in (0.9, 0.1, 0.8, 0.0, 0.7, 0.2):
        state, action = step(state, severity, CFG)
        assert action is None
    assert state.open_event_id is None


def test_update_only_when_severity_exceeds_max() -> None:
    state, _ = step(KeyState(key="disk"), 0.8, CFG)
    state, _ = step(state, 0.6, CFG)
    assert isinstance(state, KeyState)
    state, action = step(state, 0.6, CFG)
    assert action is None
    state, action = step(state, 0.9, CFG)
    assert isinstance(action, UpdateSeverity)
    assert action.severity == 0.9
    assert state.max_severity == 0.9
    state, action = step(state, 0.7, CFG)
    assert action is None


def test_low_readings_heal_after_confirmation() -> None:
    state = KeyState(key="disk", open_event_id=5, max_severity=0.8)
    state, action = step(state, 0.05, CFG)
    assert action is None
    assert state.consecutive_low == 1
    assert state.open_event_id == 5
    state, action = step(state, 0.05, CFG)
    assert isinstance(action, HealEvent)
    assert state.open_event_id is None
    assert state.max_severity == 0.0


def test_mid_readings_reset_low_counter_and_keep_event_open() -> None:
    state = KeyState(key="disk", open_event_id=5, max_severity=0.8)
    state, _ = step(state, 0.05, CFG)
    assert state.consecutive_low == 1
    state, action = step(state, 0.2, CFG)
    assert action is None
    assert state.consecutive_low == 0
    assert state.open_event_id == 5


def test_key_can_open_again_after_healing() -> None:
    state = KeyState(key="disk", open_event_id=5, max_severity=0.8)
    state, _ = step(state, 0.0, CFG)
    state, action = step(state, 0.0, CFG)
    assert isinstance(action, HealEvent)
    state, action = step(state, 0.9, CFG)
    assert action is None
    state, action = step(state, 0.9, CFG)
    assert isinstance(action, OpenEvent)


def test_step_clips_and_accepts_single_confirm() -> None:
    cfg = StressConfig(open_threshold=0.35, close_threshold=0.15, confirm_polls=1)
    _, action = step(KeyState(key="disk"), 5.0, cfg)
    assert isinstance(action, OpenEvent)
    assert action.severity == 1.0


def test_heal_progress_semantics() -> None:
    day = 86400.0
    open_event = _event(healed_at=None)
    assert heal_progress(open_event, 10_000.0, 3.0) == 0.0
    healed = _event(healed_at=1000)
    assert heal_progress(healed, 500.0, 3.0) == 0.0
    assert heal_progress(healed, 1000.0, 3.0) == 0.0
    assert math.isclose(heal_progress(healed, 1000.0 + 1.5 * day, 3.0), 0.5, rel_tol=1e-6)
    assert heal_progress(healed, 1000.0 + 30 * day, 3.0) == 1.0
    assert heal_progress(healed, 1000.0 + day, 0.0) == 1.0
