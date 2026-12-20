"""Decayed wear accumulation, maturity and normalized render intensities."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from lore.clock import parse_day
from lore.config import ModelConfig
from lore.model.grids import GRID_H, GRID_W, gaussian_blur

if TYPE_CHECKING:
    from lore.store.repo import Repository

logger = logging.getLogger(__name__)

MAX_WEAR = 0.95
WEAR_BLUR_SIGMA = 1.2


@dataclass(frozen=True)
class WearState:
    """Render-ready wear intensities as of a date."""

    traffic: np.ndarray
    dwell: np.ndarray
    clicks: np.ndarray
    maturity: float
    as_of: str

    @property
    def traffic_w(self) -> np.ndarray:
        """Traffic intensity for rendering."""
        return self.traffic

    @property
    def dwell_w(self) -> np.ndarray:
        """Dwell intensity for rendering."""
        return self.dwell

    @property
    def clicks_w(self) -> np.ndarray:
        """Click intensity for rendering."""
        return self.clicks

    @classmethod
    def pristine(cls, as_of: str) -> WearState:
        """Return a state with no wear at all."""
        zeros = np.zeros((GRID_H, GRID_W), dtype=np.float32)
        return cls(
            traffic=zeros.copy(), dwell=zeros.copy(), clicks=zeros.copy(), maturity=0.0, as_of=as_of
        )


def maturity_from_hours(active_hours: float, maturity_hours: float) -> float:
    """Return maturity in [0, 1] from total active hours."""
    if maturity_hours <= 0:
        return 1.0 if active_hours > 0 else 0.0
    return float(1.0 - np.exp(-max(active_hours, 0.0) / maturity_hours))


def intensity_from_counts(counts: np.ndarray, max_wear: float) -> np.ndarray:
    """Normalize decayed counts to a blurred intensity map in [0, max_wear]."""
    x = np.log1p(counts.astype(np.float32))
    peak = float(x.max()) if x.size else 0.0
    if peak <= 0.0:
        return np.zeros_like(x, dtype=np.float32)
    ref = max(float(np.percentile(x, 99.5)), 1e-6)
    w = np.clip(x / ref, 0.0, 1.0) * float(max_wear)
    return gaussian_blur(w.astype(np.float32), WEAR_BLUR_SIGMA).astype(np.float32)


def _decayed_layer(
    repo: Repository,
    days: list[str],
    layer: str,
    half_life: float,
    as_of_date: object,
    monitor: int,
) -> np.ndarray:
    total = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    prev = None
    for day in days:
        grid = repo.get_day_grid(day, layer, monitor)
        if grid is None:
            continue
        current = parse_day(day)
        if prev is None:
            total += grid.astype(np.float32)
        else:
            gap = max((current - prev).days, 0)
            if gap:
                total *= np.float32(0.5 ** (gap / half_life))
            total += grid.astype(np.float32)
        prev = current
    if prev is not None:
        gap = max((as_of_date - prev).days, 0)  # type: ignore[operator]
        if gap:
            total *= np.float32(0.5 ** (gap / half_life))
    return total


def compute_wear(repo: Repository, as_of: str, cfg: ModelConfig, monitor: int = 0) -> WearState:
    """Compute decayed wear as of a date following the half-life formula."""
    as_of_date = parse_day(as_of)
    days = [day for day in repo.list_days() if day <= as_of]
    active_hours = repo.total_active_seconds(until_day=as_of) / 3600.0
    maturity = maturity_from_hours(active_hours, cfg.maturity_hours)
    max_wear = MAX_WEAR * maturity
    layers = {
        "traffic": cfg.half_life_traffic_days,
        "dwell": cfg.half_life_dwell_days,
        "clicks": cfg.half_life_clicks_days,
    }
    out: dict[str, np.ndarray] = {}
    for layer, half_life in layers.items():
        sums = _decayed_layer(repo, days, layer, half_life, as_of_date, monitor)
        out[layer] = intensity_from_counts(sums, max_wear)
    return WearState(
        traffic=out["traffic"],
        dwell=out["dwell"],
        clicks=out["clicks"],
        maturity=maturity,
        as_of=as_of,
    )
