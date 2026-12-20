"""Coarse 256x144 grids: stamping, compression and numeric helpers."""

from __future__ import annotations

import math
import zlib
from typing import Any

import numpy as np
from PIL import Image

GRID_W = 256
GRID_H = 144


def empty_grid() -> np.ndarray:
    """Return a zeroed uint32 grid of GRID_H x GRID_W."""
    return np.zeros((GRID_H, GRID_W), dtype=np.uint32)


def to_cell(x: float, y: float) -> tuple[int, int]:
    """Map normalized [0,1] coordinates to a (column, row) cell, clamped."""
    cx = int(np.clip(x, 0.0, 1.0) * GRID_W)
    cy = int(np.clip(y, 0.0, 1.0) * GRID_H)
    return min(cx, GRID_W - 1), min(cy, GRID_H - 1)


def stamp_point(grid: np.ndarray, x: float, y: float, amount: int = 1) -> None:
    """Increment the cell at a normalized point."""
    cx, cy = to_cell(x, y)
    grid[cy, cx] += amount


def _bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Return visited cells from (x0,y0) to (x1,y1), excluding the start cell."""
    cells: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
        cells.append((x, y))
    return cells


def stamp_segment(
    grid: np.ndarray, x0: float, y0: float, x1: float, y1: float, amount: int = 1
) -> None:
    """Stamp a Bresenham line between two normalized points, excluding the start cell."""
    cx0, cy0 = to_cell(x0, y0)
    cx1, cy1 = to_cell(x1, y1)
    for cx, cy in _bresenham(cx0, cy0, cx1, cy1):
        grid[cy, cx] += amount


def pack(grid: np.ndarray) -> bytes:
    """Compress a grid as zlib of little-endian uint32."""
    data = np.ascontiguousarray(grid, dtype="<u4").tobytes()
    return zlib.compress(data, 6)


def unpack(blob: bytes, w: int = GRID_W, h: int = GRID_H) -> np.ndarray:
    """Decompress a stored grid blob."""
    raw = zlib.decompress(blob)
    arr = np.frombuffer(raw, dtype="<u4")
    if arr.size != w * h:
        raise ValueError(f"grid blob has {arr.size} cells, expected {w * h}")
    return arr.reshape(h, w).astype(np.uint32).copy()


LARGE_BLUR_SIGMA = 3.0
LARGE_BLUR_PIXELS = 250_000
MIN_COARSE_SIGMA = 1.0
MIN_COARSE_DIM = 24
MAX_COARSE_FACTOR = 8


def _direct_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Exact separable Gaussian blur with a numpy convolution kernel."""
    radius = max(1, int(math.ceil(3.0 * sigma)))
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    kernel = kernel / kernel.sum()
    out = a
    for axis in (0, 1):
        pad: list[tuple[int, int]] = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(out, pad, mode="edge")
        acc = np.zeros_like(out, dtype=np.float32)
        temp = np.empty_like(out, dtype=np.float32)
        length = out.shape[axis]
        for i, weight in enumerate(kernel):
            sl: list[Any] = [slice(None), slice(None)]
            sl[axis] = slice(i, i + length)
            np.multiply(padded[tuple(sl)], np.float32(weight), out=temp)
            acc += temp
        out = acc
    return out


def gaussian_blur(arr: np.ndarray, sigma: float) -> np.ndarray:
    """Return an edge-padded Gaussian blur of a 2D float array.

    Large sigmas on large images are computed at half resolution and upsampled;
    the blurs are low-frequency anyway, so this is visually identical and 4x faster.
    """
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim != 2:
        raise ValueError("gaussian_blur expects a 2D array")
    if sigma <= 0 or a.size == 0 or a.shape[0] < 2 or a.shape[1] < 2:
        return a.copy()
    h, w = a.shape
    if a.size > LARGE_BLUR_PIXELS and min(h, w) >= 64:
        # Halve repeatedly while the image is still large and the remaining sigma
        # stays smooth. A 12 px blur on a 1080p image runs at quarter size instead of
        # half size, which is four times cheaper and visually the same.
        factor = 1
        while (
            factor < MAX_COARSE_FACTOR
            and sigma / (factor * 2.0) >= MIN_COARSE_SIGMA
            and min(h, w) // (factor * 2) >= MIN_COARSE_DIM
        ):
            factor *= 2
        core = a
        for _ in range(factor.bit_length() - 1):
            core = _halve(core)
        blurred = _direct_blur(core, sigma / factor)
        image = Image.fromarray(np.ascontiguousarray(blurred))
        upsampled = image.resize((w, h), Image.Resampling.BICUBIC)
        return np.array(upsampled, dtype=np.float32, copy=True)
    return _direct_blur(a, sigma)


def _halve(a: np.ndarray) -> np.ndarray:
    """Average 2x2 blocks, repeating the last row or column when the size is odd."""
    h, w = a.shape
    padded = a
    if h % 2 or w % 2:
        padded = np.pad(a, ((0, h % 2), (0, w % 2)), mode="edge")
    total = padded[0::2, 0::2] + padded[0::2, 1::2]
    total += padded[1::2, 0::2]
    total += padded[1::2, 1::2]
    total *= np.float32(0.25)
    return total.astype(np.float32, copy=False)
