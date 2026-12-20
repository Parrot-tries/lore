"""OKLab / OKLCH reference values, roundtrips and gamut clamping."""

from __future__ import annotations

import numpy as np
import pytest

from lore.color.oklab import (
    clamp_oklch_to_srgb,
    hex_to_rgb,
    linear_to_srgb,
    oklab_to_oklch,
    oklab_to_srgb,
    oklch_to_oklab,
    rgb_to_hex,
    srgb_to_linear,
    srgb_to_oklab,
)


def test_roundtrip_random_colors() -> None:
    rng = np.random.default_rng(0)
    rgb = rng.random((200, 3))
    back = oklab_to_srgb(srgb_to_oklab(rgb))
    assert float(np.max(np.abs(back - rgb))) < 1e-4


def test_linear_roundtrip() -> None:
    values = np.linspace(0.0, 1.0, 11)
    assert np.allclose(linear_to_srgb(srgb_to_linear(values)), values, atol=1e-6)
    assert np.allclose(srgb_to_linear(linear_to_srgb(values)), values, atol=1e-6)


def test_white_is_neutral_light() -> None:
    lightness, a, b = srgb_to_oklab(np.array([1.0, 1.0, 1.0]))
    assert abs(float(lightness) - 1.0) < 1e-3
    assert abs(float(a)) < 1e-3
    assert abs(float(b)) < 1e-3


def test_black_is_zero() -> None:
    lab = srgb_to_oklab(np.array([0.0, 0.0, 0.0]))
    assert np.allclose(lab, 0.0, atol=1e-6)


def test_srgb_red_reference_values() -> None:
    lightness, chroma, hue = oklab_to_oklch(srgb_to_oklab(np.array([1.0, 0.0, 0.0])))
    assert abs(float(lightness) - 0.628) < 2e-3
    assert abs(float(chroma) - 0.258) < 2e-3
    assert abs(float(hue) - 29.2) < 0.5


def test_oklch_roundtrip() -> None:
    lab = np.array([[0.6, 0.1, -0.05], [0.3, -0.02, 0.04]])
    back = oklch_to_oklab(oklab_to_oklch(lab))
    assert np.allclose(back, lab, atol=1e-9)


def test_vectorized_shapes() -> None:
    rgb = np.random.default_rng(1).random((4, 5, 3))
    lab = srgb_to_oklab(rgb)
    assert lab.shape == (4, 5, 3)
    assert oklab_to_srgb(lab).shape == (4, 5, 3)
    assert oklab_to_oklch(lab).shape == (4, 5, 3)


@pytest.mark.parametrize(
    ("lightness", "chroma", "hue"),
    [
        (0.7, 0.4, 30.0),
        (0.5, 0.35, 150.0),
        (0.95, 0.3, 260.0),
        (0.2, 0.3, 300.0),
        (0.62, 0.05, 45.0),
        (0.5, 0.0, 0.0),
    ],
)
def test_clamp_oklch_stays_in_gamut(lightness: float, chroma: float, hue: float) -> None:
    rgb = np.asarray(clamp_oklch_to_srgb(lightness, chroma, hue)).reshape(3)
    assert float(rgb.min()) >= 0.0
    assert float(rgb.max()) <= 1.0
    back = oklab_to_oklch(srgb_to_oklab(rgb.astype(np.float64)))
    assert abs(float(back[0]) - lightness) < 0.02
    assert float(back[1]) <= chroma + 1e-4


def test_clamp_vectorized() -> None:
    rgb = clamp_oklch_to_srgb(np.array([0.5, 0.8]), np.array([0.3, 0.2]), np.array([30.0, 200.0]))
    assert np.asarray(rgb).shape == (2, 3)
    assert float(np.asarray(rgb).min()) >= 0.0
    assert float(np.asarray(rgb).max()) <= 1.0


def test_hex_helpers() -> None:
    rgb = hex_to_rgb("#FF8000")
    assert np.allclose(rgb, [1.0, 128 / 255, 0.0])
    assert rgb_to_hex(rgb) == "#ff8000"
    assert rgb_to_hex(np.array([-1.0, 2.0, 0.5])) == "#00ff80"
    with pytest.raises(ValueError):
        hex_to_rgb("#fff")
