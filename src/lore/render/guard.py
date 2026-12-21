"""Legibility guard and safe-zone attenuation maps."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from lore.model.grids import GRID_H, GRID_W, gaussian_blur
from lore.render.noise import resize

ZONE_FLOOR = 0.25
ZONE_BLUR_SIGMA = 2.0
TILE_PX = 64.0
FEATHER_SIGMA = 4.0


def safe_zone_map(
    width: int, height: int, safe_zones: tuple[tuple[float, float, float, float], ...]
) -> np.ndarray:
    """Return Z in [0.25, 1]; effects fade to 25% inside safe zones."""
    mask = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    for x0, y0, x1, y1 in safe_zones:
        cx0 = int(np.clip(math.floor(x0 * GRID_W), 0, GRID_W))
        cx1 = int(np.clip(math.ceil(x1 * GRID_W), 0, GRID_W))
        cy0 = int(np.clip(math.floor(y0 * GRID_H), 0, GRID_H))
        cy1 = int(np.clip(math.ceil(y1 * GRID_H), 0, GRID_H))
        if cx1 > cx0 and cy1 > cy0:
            mask[cy0:cy1, cx0:cx1] = 1.0
    blurred = gaussian_blur(mask, ZONE_BLUR_SIGMA)
    upsampled = np.clip(resize(blurred, (width, height)), 0.0, 1.0)
    return (1.0 - (1.0 - ZONE_FLOOR) * upsampled).astype(np.float32)


def zone_map(req: Any, shape: tuple[int, int]) -> np.ndarray:
    """Return the cached safe-zone map for a request, computing it if needed."""
    h, w = shape
    cached = getattr(req, "safe_map", None)
    if isinstance(cached, np.ndarray) and cached.shape == (h, w):
        return cached
    return safe_zone_map(w, h, req.safe_zones)


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Return Rec.709 luma from gamma-encoded RGB."""
    arr = np.asarray(rgb, dtype=np.float32)
    return (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]).astype(np.float32)


def tile_stds(luma: np.ndarray, tile: int) -> np.ndarray:
    """Return the luminance standard deviation of each tile."""
    arr = np.asarray(luma, dtype=np.float32)
    h, w = arr.shape
    ny = max(1, math.ceil(h / tile))
    nx = max(1, math.ceil(w / tile))
    ph, pw = ny * tile, nx * tile
    padded = np.zeros((ph, pw), dtype=np.float32)
    padded[:h, :w] = arr
    blocks = padded.reshape(ny, tile, nx, tile)
    row_counts = np.minimum(tile, np.maximum(h - np.arange(ny) * tile, 0))
    col_counts = np.minimum(tile, np.maximum(w - np.arange(nx) * tile, 0))
    counts = (row_counts[:, None] * col_counts[None, :]).astype(np.float64)
    sums = blocks.sum(axis=(1, 3), dtype=np.float64)
    means = sums / counts
    squares = np.einsum("ijkl,ijkl->ik", blocks, blocks, dtype=np.float64) / counts
    variance = np.maximum(squares - means * means, 0.0)
    return np.sqrt(variance).astype(np.float32)


def max_tile_std(rgb: np.ndarray, tile: int) -> float:
    """Return the largest tile luminance standard deviation."""
    return float(tile_stds(luminance(rgb), tile).max())


def enforce(rgb: np.ndarray, budget: float, px: float = 1.0, iterations: int = 2) -> np.ndarray:
    """Blend high-variance tiles toward a blurred copy until the budget holds."""
    out = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0).copy()
    h, w = out.shape[:2]
    tile = max(8, int(round(TILE_PX * px)))
    sigma = max(4.0, 12.0 * px)
    blurred: np.ndarray | None = None
    for _ in range(max(1, int(iterations))):
        luma = luminance(out)
        stds = tile_stds(luma, tile)
        if float(np.max(stds)) <= budget:
            break
        k_tiles = np.clip((stds - budget) / max(budget, 1e-6), 0.0, 1.0)
        k = np.repeat(np.repeat(k_tiles, tile, axis=0), tile, axis=1)
        k_map: np.ndarray = np.zeros((h, w), dtype=np.float32)
        kh, kw = min(h, k.shape[0]), min(w, k.shape[1])
        k_map[:kh, :kw] = k[:kh, :kw]
        k_map = np.clip(gaussian_blur(k_map, max(FEATHER_SIGMA * px, 1.0)), 0.0, 1.0)
        if blurred is None:
            blurred = gaussian_blur_rgb(out, sigma)
        out += (blurred - out) * k_map[..., None]
        np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32)


def gaussian_blur_rgb(rgb: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur each channel of an RGB float image."""
    out = np.empty_like(rgb, dtype=np.float32)
    for channel in range(3):
        out[..., channel] = gaussian_blur(rgb[..., channel], sigma)
    return out
