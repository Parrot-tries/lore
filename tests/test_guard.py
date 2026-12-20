"""Legibility guard bound and safe-zone maps."""

from __future__ import annotations

import numpy as np

from lore.render.guard import (
    enforce,
    luminance,
    max_tile_std,
    safe_zone_map,
    tile_stds,
    zone_map,
)


def _noise_image(height: int = 180, width: int = 320, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    binary = (rng.random((height, width, 3)) > 0.5).astype(np.float32)
    return (0.1 + 0.8 * binary).astype(np.float32)


def test_guard_bounds_a_high_contrast_noise_image() -> None:
    budget = 0.085
    noisy = _noise_image()
    assert max_tile_std(noisy, 64) > budget * 3
    calm = enforce(noisy, budget, px=0.4)
    assert calm.shape == noisy.shape
    assert float(calm.min()) >= 0.0
    assert float(calm.max()) <= 1.0
    tile = max(8, int(round(64 * 0.4)))
    assert max_tile_std(calm, tile) <= budget * 1.15


def test_guard_leaves_calm_image_untouched() -> None:
    calm = np.full((120, 160, 3), 0.3, dtype=np.float32)
    calm[40:80, 60:100] += 0.01
    out = enforce(calm, 0.085, px=1.0)
    assert np.allclose(out, calm, atol=1e-6)


def test_guard_result_is_deterministic() -> None:
    noisy = _noise_image(seed=9)
    first = enforce(noisy, 0.085, px=0.5)
    second = enforce(noisy, 0.085, px=0.5)
    assert np.array_equal(first, second)


def test_safe_zone_map_values_and_shape() -> None:
    zones = ((0.02, 0.04, 0.22, 0.60),)
    width, height = 320, 180
    z_map = safe_zone_map(width, height, zones)
    assert z_map.shape == (height, width)
    assert float(z_map.min()) >= 0.25 - 1e-6
    assert float(z_map.max()) <= 1.0 + 1e-6
    inside = z_map[int(0.1 * height) : int(0.55 * height), int(0.05 * width) : int(0.19 * width)]
    outside = z_map[int(0.1 * height) : int(0.55 * height), int(0.40 * width) : int(0.60 * width)]
    assert float(inside.mean()) <= 0.40
    assert float(outside.mean()) >= 0.97


def test_safe_zone_map_empty_zones_is_all_ones() -> None:
    z_map = safe_zone_map(64, 48, ())
    assert np.allclose(z_map, 1.0)


def test_safe_zone_map_multiple_and_degenerate_zones() -> None:
    zones = ((0.0, 0.0, 0.2, 0.2), (0.8, 0.8, 1.0, 1.0), (0.5, 0.5, 0.5, 0.6))
    z_map = safe_zone_map(100, 60, zones)
    assert float(z_map[5, 5]) <= 0.3
    assert float(z_map[55, 95]) <= 0.3
    assert float(z_map[30, 50]) >= 0.95


def test_zone_map_uses_cached_map(make_req) -> None:
    req = make_req(64, 48, safe_zones=((0.0, 0.0, 0.5, 0.5),))
    computed = zone_map(req, (48, 64))
    cached = np.full((48, 64), 0.5, dtype=np.float32)
    req_cached = make_req(64, 48, safe_map=cached)
    assert zone_map(req_cached, (48, 64)) is cached
    wrong_shape = make_req(64, 48, safe_map=np.zeros((5, 5), dtype=np.float32))
    fallback = zone_map(wrong_shape, (48, 64))
    assert fallback.shape == (48, 64)
    assert computed.shape == (48, 64)


def test_luminance_and_tile_stds() -> None:
    gray = np.full((32, 32, 3), 0.5, dtype=np.float32)
    luma = luminance(gray)
    assert abs(float(luma[0, 0]) - 0.5) < 1e-6
    stds = tile_stds(luma, 16)
    assert stds.shape == (2, 2)
    assert float(stds.max()) == 0.0
