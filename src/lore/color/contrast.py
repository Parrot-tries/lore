"""WCAG relative luminance, contrast ratio and contrast nudging."""

from __future__ import annotations

import numpy as np

from lore.color.oklab import (
    clamp_oklch_to_srgb,
    oklab_to_oklch,
    srgb_to_linear,
    srgb_to_oklab,
)

STEP = 0.005


def relative_luminance(rgb: np.ndarray) -> float:
    """Return the WCAG relative luminance of an sRGB color in [0, 1]."""
    lin = srgb_to_linear(np.asarray(rgb, dtype=np.float64)[:3])
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def contrast_ratio(a: np.ndarray, b: np.ndarray) -> float:
    """Return the WCAG contrast ratio between two sRGB colors."""
    la = relative_luminance(a)
    lb = relative_luminance(b)
    lighter = max(la, lb)
    darker = min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def ensure_contrast(fg: np.ndarray, bg: np.ndarray, min_ratio: float) -> np.ndarray:
    """Nudge fg OKLCH lightness in 0.005 steps until contrast against bg is met."""
    fg_rgb = np.clip(np.asarray(fg, dtype=np.float64)[:3], 0.0, 1.0)
    bg_rgb = np.clip(np.asarray(bg, dtype=np.float64)[:3], 0.0, 1.0)
    if contrast_ratio(fg_rgb, bg_rgb) >= min_ratio:
        return fg_rgb.astype(np.float32)
    lightness, chroma, hue = oklab_to_oklch(srgb_to_oklab(fg_rgb))
    bg_lightness = float(srgb_to_oklab(bg_rgb)[0])
    direction = 1.0 if lightness >= bg_lightness else -1.0
    best = fg_rgb
    current = float(lightness)
    for _ in range(300):
        current = float(np.clip(current + direction * STEP, 0.0, 1.0))
        candidate = np.clip(
            np.asarray(clamp_oklch_to_srgb(current, float(chroma), float(hue))).reshape(3),
            0.0,
            1.0,
        )
        best = candidate
        if contrast_ratio(candidate, bg_rgb) >= min_ratio:
            return candidate.astype(np.float32)
        if current <= 0.0 or current >= 1.0:
            break
    return best.astype(np.float32)
