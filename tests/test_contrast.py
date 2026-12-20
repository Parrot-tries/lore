"""WCAG contrast math and the contrast nudge."""

from __future__ import annotations

import numpy as np

from lore.color.contrast import contrast_ratio, ensure_contrast, relative_luminance
from lore.color.oklab import hex_to_rgb


def test_black_white_is_21() -> None:
    black = np.array([0.0, 0.0, 0.0])
    white = np.array([1.0, 1.0, 1.0])
    assert abs(contrast_ratio(black, white) - 21.0) < 1e-6
    assert contrast_ratio(white, white) == 1.0
    assert abs(relative_luminance(white) - 1.0) < 1e-6
    assert relative_luminance(black) == 0.0


def test_contrast_is_symmetric() -> None:
    a = hex_to_rgb("#334455")
    b = hex_to_rgb("#ddeeff")
    assert abs(contrast_ratio(a, b) - contrast_ratio(b, a)) < 1e-9


def test_ensure_contrast_lightens_dark_foreground_on_dark_background() -> None:
    bg = hex_to_rgb("#102030")
    fg = hex_to_rgb("#152030")
    fixed = np.asarray(ensure_contrast(fg, bg, 7.0)).reshape(3)
    assert contrast_ratio(fixed, bg) >= 7.0
    assert float(fixed.mean()) > float(fg.mean())


def test_ensure_contrast_darkens_light_foreground_on_light_background() -> None:
    bg = hex_to_rgb("#f4f4f0")
    fg = hex_to_rgb("#b0b0b0")
    fixed = np.asarray(ensure_contrast(fg, bg, 4.5)).reshape(3)
    assert contrast_ratio(fixed, bg) >= 4.5
    assert float(fixed.mean()) < float(fg.mean())


def test_ensure_contrast_returns_input_when_already_ok() -> None:
    bg = np.array([0.0, 0.0, 0.0])
    fg = np.array([1.0, 1.0, 1.0])
    fixed = np.asarray(ensure_contrast(fg, bg, 4.5)).reshape(3)
    assert np.allclose(fixed, fg)


def test_ensure_contrast_terminates_on_impossible_target() -> None:
    bg = np.array([0.5, 0.5, 0.5])
    fg = np.array([0.5, 0.5, 0.5])
    fixed = np.asarray(ensure_contrast(fg, bg, 20.0)).reshape(3)
    assert fixed.shape == (3,)
    assert 0.0 <= float(fixed.min()) <= float(fixed.max()) <= 1.0
