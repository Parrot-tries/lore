"""Moss coverage calibration, monotonicity and compositing."""

from __future__ import annotations

import numpy as np

from lore.render.compose import EffectFlags
from lore.render.moss import MIN_NEGLECT, apply, build_mask, build_texture, moss_target

SHAPE = (144, 256)
PX = SHAPE[0] / 1080.0


def test_moss_target_monotonic_and_zero_below_threshold() -> None:
    assert moss_target(0.0, 0.35) == 0.0
    assert moss_target(0.079, 0.35) == 0.0
    assert moss_target(MIN_NEGLECT - 0.001, 0.35) == 0.0
    values = [moss_target(n, 0.35) for n in (0.1, 0.3, 0.6, 0.9, 1.0)]
    assert all(a < b for a, b in zip(values, values[1:], strict=False))
    assert abs(moss_target(1.0, 0.35) - 0.35) < 1e-6
    assert abs(moss_target(0.5, 0.5) - 0.5 * 0.5**1.2) < 1e-6


def test_moss_area_fraction_matches_target_within_three_percent() -> None:
    for neglect in (0.2, 0.45, 0.7, 0.95):
        mask, target = build_mask(SHAPE, 7, neglect, 0.35, PX)
        assert target > 0.0
        fraction = float((mask > 0.5).mean())
        assert abs(fraction - target) <= 0.03, (neglect, fraction, target)


def test_moss_coverage_monotonic_in_neglect() -> None:
    fractions = []
    for neglect in (0.15, 0.35, 0.55, 0.75, 0.95):
        mask, _ = build_mask(SHAPE, 7, neglect, 0.35, PX)
        fractions.append(float((mask > 0.5).mean()))
    assert all(a < b for a, b in zip(fractions, fractions[1:], strict=False))


def test_moss_absent_below_threshold() -> None:
    mask, target = build_mask(SHAPE, 7, 0.05, 0.35, PX)
    assert target == 0.0
    assert float(np.abs(mask).max()) == 0.0


def test_moss_mask_is_deterministic_and_seed_dependent() -> None:
    a, _ = build_mask(SHAPE, 7, 0.6, 0.35, PX)
    b, _ = build_mask(SHAPE, 7, 0.6, 0.35, PX)
    c, _ = build_mask(SHAPE, 8, 0.6, 0.35, PX)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_moss_texture_range() -> None:
    texture = build_texture((48, 64), 7, 0.5)
    assert texture.shape == (48, 64)
    assert float(texture.min()) >= 0.0
    assert float(texture.max()) <= 1.0
    assert float(texture.std()) > 0.02


def test_moss_apply_greens_the_image(palette, make_req) -> None:
    rgb = np.full((120, 200, 3), 0.22, dtype=np.float32)
    req = make_req(
        200,
        120,
        flags=EffectFlags(moss=True),
        neglect=0.85,
        max_moss_coverage=0.35,
        strength=0.9,
    )
    out = apply(rgb, palette, req, px=120 / 1080.0)
    assert out.shape == rgb.shape
    green_before = float((rgb[..., 1] - 0.5 * (rgb[..., 0] + rgb[..., 2])).mean())
    green_after = float((out[..., 1] - 0.5 * (out[..., 0] + out[..., 2])).mean())
    assert green_after > green_before + 0.005


def test_moss_apply_noop_for_clean_machine_and_flags(palette, make_req) -> None:
    rgb = np.full((96, 128, 3), 0.22, dtype=np.float32)
    clean = apply(rgb, palette, make_req(128, 96, flags=EffectFlags(moss=True), neglect=0.05), 0.1)
    assert np.array_equal(clean, rgb)
    off = apply(
        rgb,
        palette,
        make_req(128, 96, flags=EffectFlags(moss=False), neglect=0.9),
        0.1,
    )
    assert np.array_equal(off, rgb)
