"""OKLab / OKLCH conversions after Bjorn Ottosson's reference formulas."""

from __future__ import annotations

import numpy as np


def srgb_to_linear(c: np.ndarray | float) -> np.ndarray:
    """Convert gamma-encoded sRGB in [0, 1] to linear light."""
    arr = np.asarray(c, dtype=np.float64)
    return np.where(arr <= 0.04045, arr / 12.92, ((np.maximum(arr, 0.0) + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray | float) -> np.ndarray:
    """Convert linear light to gamma-encoded sRGB (unclipped)."""
    arr = np.asarray(c, dtype=np.float64)
    safe = np.maximum(arr, 0.0)
    encoded = np.where(safe <= 0.0031308, 12.92 * safe, 1.055 * safe ** (1.0 / 2.4) - 0.055)
    return np.where(arr < 0.0, -encoded, encoded)


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB in [0, 1] with shape (..., 3) to OKLab."""
    arr = np.asarray(rgb, dtype=np.float64)
    lin = srgb_to_linear(arr)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    long_ = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    med_ = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    short_ = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = np.cbrt(long_)
    m_ = np.cbrt(med_)
    s_ = np.cbrt(short_)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return np.stack([lightness, a, bb], axis=-1)


def oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    """Convert OKLab with shape (..., 3) to sRGB (unclipped)."""
    arr = np.asarray(lab, dtype=np.float64)
    lightness, a, b = arr[..., 0], arr[..., 1], arr[..., 2]
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b
    l_lin = l_**3
    m_lin = m_**3
    s_lin = s_**3
    r = 4.0767416621 * l_lin - 3.3077115913 * m_lin + 0.2309699292 * s_lin
    g = -1.2684380046 * l_lin + 2.6097574011 * m_lin - 0.3413193965 * s_lin
    bb = -0.0041960863 * l_lin - 0.7034186147 * m_lin + 1.7076147010 * s_lin
    return linear_to_srgb(np.stack([r, g, bb], axis=-1))


def oklab_to_oklch(lab: np.ndarray) -> np.ndarray:
    """Convert OKLab to OKLCH; hue is in degrees [0, 360)."""
    arr = np.asarray(lab, dtype=np.float64)
    lightness = arr[..., 0]
    a = arr[..., 1]
    b = arr[..., 2]
    chroma = np.hypot(a, b)
    hue = np.degrees(np.arctan2(b, a)) % 360.0
    return np.stack([lightness, chroma, hue], axis=-1)


def oklch_to_oklab(lch: np.ndarray) -> np.ndarray:
    """Convert OKLCH (hue in degrees) to OKLab."""
    arr = np.asarray(lch, dtype=np.float64)
    lightness, chroma, hue = arr[..., 0], arr[..., 1], arr[..., 2]
    radians = np.radians(hue)
    return np.stack([lightness, chroma * np.cos(radians), chroma * np.sin(radians)], axis=-1)


def _oklch_to_linear(lightness: np.ndarray, chroma: np.ndarray, hue: np.ndarray) -> np.ndarray:
    """Convert OKLCH straight to linear sRGB, keeping out-of-gamut values."""
    lch = np.stack(np.broadcast_arrays(lightness, chroma, hue), axis=-1)
    lab = oklch_to_oklab(lch)
    lightness_, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    l_ = lightness_ + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness_ - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness_ - 0.0894841775 * a - 1.2914855480 * b
    l_lin, m_lin, s_lin = l_**3, m_**3, s_**3
    r = 4.0767416621 * l_lin - 3.3077115913 * m_lin + 0.2309699292 * s_lin
    g = -1.2684380046 * l_lin + 2.6097574011 * m_lin - 0.3413193965 * s_lin
    bb = -0.0041960863 * l_lin - 0.7034186147 * m_lin + 1.7076147010 * s_lin
    return np.stack([r, g, bb], axis=-1)


def clamp_oklch_to_srgb(lightness: float, chroma: float, hue: float) -> np.ndarray:
    """Return sRGB in [0, 1], reducing chroma by bisection until in gamut."""
    l_arr = np.clip(np.asarray(lightness, dtype=np.float64), 0.0, 1.0)
    c_arr = np.maximum(np.asarray(chroma, dtype=np.float64), 0.0)
    h_arr = np.asarray(hue, dtype=np.float64)
    l_b, c_b, h_b = np.broadcast_arrays(l_arr, c_arr, h_arr)
    linear = _oklch_to_linear(l_b, c_b, h_b)
    in_gamut = np.all((linear >= -1e-7) & (linear <= 1.0 + 1e-7), axis=-1)
    lo = np.zeros_like(c_b, dtype=np.float64)
    hi = np.where(in_gamut, c_b, c_b)
    for _ in range(28):
        mid = 0.5 * (lo + hi)
        trial = _oklch_to_linear(l_b, mid, h_b)
        ok = np.all((trial >= -1e-7) & (trial <= 1.0 + 1e-7), axis=-1)
        lo = np.where(ok, mid, lo)
        hi = np.where(ok, hi, mid)
    final_linear = np.clip(_oklch_to_linear(l_b, lo, h_b), 0.0, 1.0)
    result = np.clip(linear_to_srgb(final_linear), 0.0, 1.0)
    return np.asarray(result, dtype=np.float32) if result.ndim else result.astype(np.float64)


def hex_to_rgb(value: str) -> np.ndarray:
    """Convert #rrggbb to an RGB array in [0, 1]."""
    text = value.strip().lstrip("#")
    if len(text) != 6:
        raise ValueError(f"invalid hex color: {value!r}")
    return (
        np.array([int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)], dtype=np.float64)
        / 255.0
    )


def rgb_to_hex(rgb: np.ndarray) -> str:
    """Convert an RGB array in [0, 1] to lowercase #rrggbb."""
    arr = np.clip(np.round(np.asarray(rgb, dtype=np.float64)[:3] * 255.0), 0, 255).astype(int)
    return f"#{int(arr[0]):02x}{int(arr[1]):02x}{int(arr[2]):02x}"
