"""Decay math, gap handling, maturity and intensity normalization."""

from __future__ import annotations

import math

import numpy as np
import pytest

from lore.clock import FakeClock, parse_day, shift_day
from lore.config import ModelConfig
from lore.model.grids import GRID_H, GRID_W, empty_grid
from lore.model.wear import (
    MAX_WEAR,
    WearState,
    _decayed_layer,
    compute_wear,
    intensity_from_counts,
    maturity_from_hours,
)


def _uniform_grid(value: int) -> np.ndarray:
    grid = empty_grid()
    grid[:, :] = value
    return grid


def test_half_life_halves_after_exactly_h_days(clock: FakeClock) -> None:
    from lore.store.repo import Repository

    repo = Repository(":memory:", clock=clock)
    try:
        day0 = "2024-01-01"
        half_life = 30.0
        repo.add_to_day_grid(day0, "traffic", _uniform_grid(100))
        at_day0 = _decayed_layer(repo, [day0], "traffic", half_life, parse_day(day0), 0)
        after = shift_day(day0, 30)
        decayed = _decayed_layer(repo, [day0], "traffic", half_life, parse_day(after), 0)
        assert math.isclose(float(at_day0[0, 0]), 100.0, rel_tol=1e-4)
        assert math.isclose(float(decayed[0, 0]), 50.0, rel_tol=1e-3)
        after60 = shift_day(day0, 60)
        decayed60 = _decayed_layer(repo, [day0], "traffic", half_life, parse_day(after60), 0)
        assert math.isclose(float(decayed60[0, 0]), 25.0, rel_tol=1e-3)
    finally:
        repo.close()


def test_gap_handling_decays_between_data_days(clock: FakeClock) -> None:
    from lore.store.repo import Repository

    repo = Repository(":memory:", clock=clock)
    try:
        repo.add_to_day_grid("2024-01-01", "traffic", _uniform_grid(100))
        repo.add_to_day_grid("2024-01-31", "traffic", _uniform_grid(100))
        days = ["2024-01-01", "2024-01-31"]
        total = _decayed_layer(repo, days, "traffic", 30.0, parse_day("2024-01-31"), 0)
        # 100 halved over 30 days = 50, plus 100 on the new day = 150.
        assert math.isclose(float(total[0, 0]), 150.0, rel_tol=1e-3)
    finally:
        repo.close()


def test_empty_database_returns_zeros(clock: FakeClock) -> None:
    from lore.store.repo import Repository

    repo = Repository(":memory:", clock=clock)
    try:
        state = compute_wear(repo, "2024-03-01", ModelConfig())
        assert state.traffic.shape == (GRID_H, GRID_W)
        assert state.traffic.dtype == np.float32
        assert float(np.abs(state.traffic).max()) == 0.0
        assert float(np.abs(state.dwell).max()) == 0.0
        assert float(np.abs(state.clicks).max()) == 0.0
        assert state.maturity == 0.0
        assert state.as_of == "2024-03-01"
        assert state.traffic_w is state.traffic
        assert state.dwell_w is state.dwell
        assert state.clicks_w is state.clicks
    finally:
        repo.close()


def test_maturity_is_monotonic_and_bounded() -> None:
    values = [maturity_from_hours(h, 40.0) for h in (0, 1, 10, 40, 100, 1000)]
    assert values[0] == 0.0
    assert all(a < b for a, b in zip(values, values[1:], strict=False))
    assert values[-1] <= 1.0
    assert math.isclose(values[3], 1.0 - math.exp(-1.0), rel_tol=1e-6)
    assert maturity_from_hours(5.0, 0.0) == 1.0
    assert maturity_from_hours(-5.0, 40.0) == 0.0


def test_intensity_from_counts_zero_and_normalized() -> None:
    zeros = np.zeros((GRID_H, GRID_W), dtype=np.uint32)
    out = intensity_from_counts(zeros, 0.95)
    assert float(out.max()) == 0.0
    grid = np.zeros((GRID_H, GRID_W), dtype=np.uint32)
    grid[40:60, 80:120] = 50
    grid[70, 100] = 500
    out = intensity_from_counts(grid, 0.95)
    assert float(out.max()) <= 0.95 + 1e-5
    assert float(out.min()) >= 0.0
    assert float(out[50, 100]) > float(out[5, 5])


def test_pristine_state() -> None:
    state = WearState.pristine("2024-01-01")
    assert state.maturity == 0.0
    assert float(state.traffic.max()) == 0.0


def test_compute_wear_reads_layers_and_activity(clock: FakeClock) -> None:
    from lore.store.repo import Repository

    repo = Repository(":memory:", clock=clock)
    try:
        grid = empty_grid()
        grid[30:50, 40:90] = 80
        repo.add_to_day_grid("2024-01-01", "traffic", grid)
        repo.add_to_day_grid("2024-01-01", "dwell", _uniform_grid(5))
        repo.add_to_day_grid("2024-01-01", "clicks", _uniform_grid(2))
        repo.add_active_seconds("2024-01-01", 3600.0 * 40.0)
        state = compute_wear(repo, "2024-01-02", ModelConfig())
        assert math.isclose(state.maturity, 1.0 - math.exp(-1.0), rel_tol=1e-4)
        assert float(state.traffic.max()) > 0.0
        assert float(state.traffic.max()) <= MAX_WEAR + 1e-5
        assert float(state.dwell.max()) > 0.0
        assert float(state.clicks.max()) > 0.0
        from lore.clock import parse_day
        from lore.model.wear import _decayed_layer

        days = ["2024-01-01"]
        cfg_model = ModelConfig()
        early = _decayed_layer(
            repo, days, "traffic", cfg_model.half_life_traffic_days, parse_day("2024-01-02"), 0
        )
        late = _decayed_layer(
            repo, days, "traffic", cfg_model.half_life_traffic_days, parse_day("2024-04-01"), 0
        )
        assert float(late.max()) == pytest.approx(float(early.max()) * 0.5**1.5, rel=1e-3)
        later = compute_wear(repo, "2024-04-01", cfg_model)
        assert math.isclose(later.maturity, state.maturity, rel_tol=1e-6)
        assert float(later.traffic.max()) <= MAX_WEAR * later.maturity + 1e-5
        assert later.as_of == "2024-04-01"
    finally:
        repo.close()


def test_compute_wear_ignores_days_after_as_of(clock: FakeClock) -> None:
    from lore.store.repo import Repository

    repo = Repository(":memory:", clock=clock)
    try:
        repo.add_to_day_grid("2024-02-01", "traffic", _uniform_grid(10))
        repo.add_active_seconds("2024-02-01", 36000.0)
        early = compute_wear(repo, "2024-01-01", ModelConfig())
        assert early.maturity == 0.0
        assert float(early.traffic.max()) == 0.0
    finally:
        repo.close()
