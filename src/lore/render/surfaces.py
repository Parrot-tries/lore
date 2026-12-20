"""Procedural base surfaces: slate, paper, concrete and oak."""

from __future__ import annotations

import numpy as np
from PIL import Image

from lore.color.palette import Palette
from lore.model.grids import gaussian_blur
from lore.render.noise import fbm, resize, ridged, smoothstep, value_noise_small

STYLES = ("slate", "paper", "concrete", "oak")
BICUBIC = Image.Resampling.BICUBIC


def base_color(mode: str, palette: Palette) -> np.ndarray:
    """Return the neutral base color for a mode and palette."""
    bg = palette.rgb("bg")
    surface = palette.rgb("surface")
    if mode == "dark":
        return ((0.5 * bg + 0.5 * surface).astype(np.float32)).reshape(3)
    return surface.astype(np.float32).reshape(3)


def _tint(base: np.ndarray, field: np.ndarray) -> np.ndarray:
    """Return field[..., None] * base as a new (h, w, 3) float32 image."""
    rgb = np.empty(field.shape + (3,), dtype=np.float32)
    for channel in range(3):
        np.multiply(field, base[channel], out=rgb[..., channel])
    return rgb


def _slate(
    shape: tuple[int, int], px: float, rng: np.random.Generator, base: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    drift = fbm(shape, 220.0 * px, 5, rng)
    strat = ridged(shape, 90.0 * px, 3, rng)
    grain = value_noise_small(shape, rng)
    grain -= np.float32(0.5)
    fine = fbm(shape, 2.4 * px, 2, rng)
    lightness = drift * np.float32(0.06)
    strat -= np.float32(0.5)
    strat *= np.float32(0.018)
    lightness += strat
    lightness += np.float32(1.0)
    rgb = _tint(base, lightness)
    height = fine * np.float32(0.12)
    grain *= np.float32(0.35)
    height += grain
    height += np.float32(0.5)
    np.clip(height, 0.0, 1.0, out=height)
    return rgb, height.astype(np.float32, copy=False)


def _paper(
    shape: tuple[int, int],
    px: float,
    rng: np.random.Generator,
    base: np.ndarray,
    palette: Palette,
    mode: str,
) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape
    fiber_w = max(8, w // 8)
    fibers_small = fbm((h, fiber_w), 1.2, 3, rng)
    angle = float(rng.uniform(-10.0, 10.0))
    image = Image.fromarray(np.ascontiguousarray(fibers_small, dtype=np.float32))
    image = image.resize((w, h), BICUBIC)
    if abs(angle) > 0.1:
        image = image.rotate(angle, resample=BICUBIC, fillcolor=0.0)
    fibers = np.asarray(image, dtype=np.float32)
    grain = value_noise_small(shape, rng) - 0.5
    fine = fbm(shape, 3.0 * px, 2, rng)
    height = 0.4 * (0.5 + 0.5 * fibers) + 0.6 * (0.5 + 0.30 * grain + 0.10 * fine)
    tone = fibers * np.float32(0.020)
    tone += fine * np.float32(0.010)
    tone += np.float32(1.0)
    rgb = _tint(base, tone)
    accent = palette.rgb("accent").astype(np.float32).reshape(3)
    tint = np.float32(0.03 if mode == "dark" else 0.02)
    for channel in range(3):
        plane = rgb[..., channel]
        plane *= np.float32(1.0) - tint
        plane += accent[channel] * tint
    return rgb, np.clip(height, 0.0, 1.0).astype(np.float32)


def _concrete(
    shape: tuple[int, int], px: float, rng: np.random.Generator, base: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    blotch = fbm(shape, 400.0 * px, 3, rng)
    mid = fbm(shape, 60.0 * px, 6, rng)
    v = value_noise_small(shape, rng)
    threshold = float(np.percentile(v, 99.2))
    pores = (v >= threshold).astype(np.float32)
    pores = gaussian_blur(pores, 0.8 * px)
    grain = value_noise_small(shape, rng)
    grain -= np.float32(0.5)
    lightness = blotch * np.float32(0.04)
    lightness += mid * np.float32(0.025)
    lightness += np.float32(1.0)
    rgb = _tint(base, lightness)
    height = pores * np.float32(3.0)
    np.clip(height, 0.0, 1.0, out=height)
    height *= np.float32(-0.45)
    height += mid * np.float32(0.16)
    height += np.float32(0.5)
    grain *= np.float32(0.20)
    height += grain
    return rgb, np.clip(height, 0.0, 1.0).astype(np.float32)


def _oak(
    shape: tuple[int, int], px: float, rng: np.random.Generator, base: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape
    grain_w = max(8, w // 12)
    grain_small = fbm((h, grain_w), 1.2, 3, rng)
    grain = resize(grain_small, (w, h))
    warp = fbm(shape, 180.0 * px, 3, rng)
    period = max(14.0 * px, 2.0)
    ys = np.arange(h, dtype=np.float32)[:, None] / period
    warp *= np.float32(0.35)
    warp += ys
    warp *= np.float32(2.0 * np.pi)
    np.sin(warp, out=warp)
    rings = warp
    fine = value_noise_small(shape, rng)
    fine -= np.float32(0.5)
    lightness = grain * np.float32(0.045)
    lightness += rings * np.float32(0.05)
    lightness += np.float32(1.0)
    rgb = _tint(base, lightness)
    height = grain * np.float32(0.25)
    height += rings * np.float32(0.12)
    fine *= np.float32(0.20)
    height += fine
    height += np.float32(0.5)
    return rgb, np.clip(height, 0.0, 1.0).astype(np.float32)


def make_surface(
    style: str,
    mode: str,
    palette: Palette,
    size: tuple[int, int],
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (rgb, height) for a surface style at pixel size (width, height)."""
    width, height = int(size[0]), int(size[1])
    shape = (height, width)
    px = height / 1080.0
    base = base_color(mode, palette)
    if style == "slate":
        return _slate(shape, px, rng, base)
    if style == "paper":
        return _paper(shape, px, rng, base, palette, mode)
    if style == "concrete":
        return _concrete(shape, px, rng, base)
    if style == "oak":
        return _oak(shape, px, rng, base)
    raise ValueError(f"unknown surface style: {style!r}")


def edge_distance(shape: tuple[int, int]) -> np.ndarray:
    """Return a [0, 1] map that is 0 at the centre and 1 near the edges."""
    h, w = shape
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    return np.clip(np.sqrt(xs * xs + ys * ys) / np.float32(np.sqrt(2.0)), 0.0, 1.0)


__all__ = ["STYLES", "base_color", "edge_distance", "make_surface", "smoothstep"]
