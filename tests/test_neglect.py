"""Neglect index, easing caps and dust level."""

from __future__ import annotations

import numpy as np

from lore.clock import FakeClock, day_end_ts, shift_day
from lore.model.neglect import (
    NeglectSample,
    NeglectSignals,
    compute_dust_level,
    days_since_first_data,
    dust_level,
    ease_neglect,
    normalize_signals,
    raw_index,
    sample_from_signals,
)


def test_normalize_signals_bounds() -> None:
    clean = NeglectSignals(0.0, 0, 0, 0.0, 0.50, 0.0)
    assert all(value == 0.0 for value in normalize_signals(clean).values())
    messy = NeglectSignals(90.0, 900, 400, 9000.0, 0.99, 200.0)
    assert all(value == 1.0 for value in normalize_signals(messy).values())


def test_raw_index_weights_sum_to_one() -> None:
    clean = NeglectSignals(0.0, 0, 0, 0.0, 0.70, 0.0)
    assert raw_index(clean) == 0.0
    messy = NeglectSignals(30.0, 200, 40, 2000.0, 0.95, 45.0)
    assert abs(raw_index(messy) - 1.0) < 1e-6
    half = NeglectSignals(15.0, 100, 20, 1000.0, 0.825, 22.5)
    assert abs(raw_index(half) - 0.5) < 1e-6
    assert 0.0 <= raw_index(NeglectSignals(10.0, 30, 5, 100.0, 0.8, 5.0)) <= 1.0


def test_ease_neglect_respects_bounds_and_caps() -> None:
    assert ease_neglect(0.0, 1.0, 1.0) == 0.03
    assert ease_neglect(1.0, 0.0, 1.0) == 0.95
    assert ease_neglect(0.0, 0.03, 5.0) == 0.03
    assert ease_neglect(0.5, 0.9, 0.0) == 0.5 + 0.03 / 24.0
    assert ease_neglect(0.5, 0.1, 0.0) == 0.5 - 0.05 / 24.0
    assert ease_neglect(0.5, 0.5, 1.0) == 0.5
    assert 0.0 <= ease_neglect(0.99, 1.0, 10.0) <= 1.0
    assert 0.0 <= ease_neglect(0.01, 0.0, 10.0) <= 1.0


def test_ease_neglect_converges_monotonically() -> None:
    rising = []
    value = 0.0
    for _ in range(40):
        value = ease_neglect(value, 0.6, 1.0)
        rising.append(value)
    assert all(a <= b for a, b in zip(rising, rising[1:], strict=False))
    assert rising[-1] > 0.5

    falling = []
    value = 0.6
    for _ in range(40):
        value = ease_neglect(value, 0.0, 1.0)
        falling.append(value)
    assert all(a >= b for a, b in zip(falling, falling[1:], strict=False))
    assert falling[-1] < 0.05


def test_ease_is_asymmetric() -> None:
    up = ease_neglect(0.2, 1.0, 1.0) - 0.2
    down = 0.8 - ease_neglect(0.8, 0.0, 1.0)
    assert down > up
    assert np.isclose(down, 0.05)


def test_dust_level_formula_and_cap() -> None:
    assert dust_level(0.0, 30.0) == 0.0
    assert abs(dust_level(30.0, 30.0) - 0.65) < 1e-6
    assert abs(dust_level(120.0, 30.0) - 0.65) < 1e-6
    mid = dust_level(15.0, 30.0)
    assert 0.0 < mid < 0.65


def test_sample_from_signals_stores_normalized_values() -> None:
    signals = NeglectSignals(15.0, 100, 20, 1000.0, 0.825, 22.5)
    sample = sample_from_signals(signals, ts=1000, prev_index=0.0, elapsed_days=1.0)
    assert isinstance(sample, NeglectSample)
    assert sample.ts == 1000
    assert sample.uptime_days == 15.0
    assert abs(sample.index_value - 0.03) < 1e-9
    assert 0.0 <= sample.downloads <= 1.0


def test_dust_level_uses_wipe_ritual_and_first_day(clock: FakeClock, repo) -> None:
    assert days_since_first_data(repo, clock) == 0.0
    today = clock.today()
    first = shift_day(today, -20)
    repo.add_active_seconds(first, 10.0)
    assert days_since_first_data(repo, clock) == 20.0
    assert abs(compute_dust_level(repo, clock, 30.0) - dust_level(20.0, 30.0)) < 1e-6
    repo.add_ritual("wipe", int(day_end_ts(today)) - 3600)
    after_wipe = compute_dust_level(repo, clock, 30.0)
    assert after_wipe < 0.01
    old_wipe = int(day_end_ts(today)) - 3600
    as_of_later = old_wipe + 15 * 86400
    assert compute_dust_level(repo, clock, 30.0, until_ts=as_of_later) > after_wipe
