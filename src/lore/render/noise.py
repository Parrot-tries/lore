"""Procedural noise: Perlin-style gradients, fbm, ridged and 1D periodic noise."""

from __future__ import annotations

import numpy as np
from PIL import Image

BICUBIC = Image.Resampling.BICUBIC
WHITE_CELL = 2.6
REDUCED_DIVISOR = 4.0


def resize(arr: np.ndarray, size: tuple[int, int], resample: int = BICUBIC) -> np.ndarray:
    """Resize a 2D float array to (width, height) with bicubic interpolation."""
    a = np.ascontiguousarray(arr, dtype=np.float32)
    image = Image.fromarray(a)
    out = image.resize((max(1, int(size[0])), max(1, int(size[1]))), resample)
    return np.array(out, dtype=np.float32, copy=True)


def smoothstep(
    edge0: float | np.ndarray, edge1: float | np.ndarray, x: np.ndarray | float
) -> np.ndarray:
    """Hermite smoothstep; edges may be equal or reversed (descending)."""
    e0 = np.asarray(edge0, dtype=np.float32)
    e1 = np.asarray(edge1, dtype=np.float32)
    span = e1 - e0
    safe = np.where(np.abs(span) < 1e-6, np.float32(1.0), span)
    t = np.clip((np.asarray(x, dtype=np.float32) - e0) / safe, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def _fade(t: np.ndarray) -> np.ndarray:
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def gradient_noise(shape: tuple[int, int], cell: float, rng: np.random.Generator) -> np.ndarray:
    """Perlin-style 2D gradient noise in [-1, 1] with lattice spacing cell pixels."""
    h, w = int(shape[0]), int(shape[1])
    spacing = max(float(cell), 1e-3)
    nx = int(np.ceil(w / spacing)) + 2
    ny = int(np.ceil(h / spacing)) + 2
    angles = rng.uniform(0.0, 2.0 * np.pi, size=(ny, nx)).astype(np.float32)
    gx_flat = np.ascontiguousarray(np.cos(angles)).ravel()
    gy_flat = np.ascontiguousarray(np.sin(angles)).ravel()
    xs = np.arange(w, dtype=np.float32) / np.float32(spacing)
    ys = np.arange(h, dtype=np.float32) / np.float32(spacing)
    xi = np.floor(xs).astype(np.int32)
    yi = np.floor(ys).astype(np.int32)
    xf = (xs - xi.astype(np.float32))[None, :]
    yf = (ys - yi.astype(np.float32))[:, None]
    base = yi[:, None].astype(np.int32) * np.int32(nx) + xi[None, :].astype(np.int32)
    u = _fade(xf)
    v = _fade(yf)
    xf1 = xf - np.float32(1.0)
    yf1 = yf - np.float32(1.0)
    n00 = np.take(gx_flat, base) * xf + np.take(gy_flat, base) * yf
    n10 = np.take(gx_flat, base + 1) * xf1 + np.take(gy_flat, base + 1) * yf
    n01 = np.take(gx_flat, base + nx) * xf + np.take(gy_flat, base + nx) * yf1
    n11 = np.take(gx_flat, base + nx + 1) * xf1 + np.take(gy_flat, base + nx + 1) * yf1
    top = n00 + u * (n10 - n00)
    bottom = n01 + u * (n11 - n01)
    out = top + v * (bottom - top)
    return np.clip(out * np.float32(1.4142135), -1.0, 1.0).astype(np.float32)


def _octave(shape: tuple[int, int], cell: float, rng: np.random.Generator) -> np.ndarray:
    """Gradient noise for one octave, computed on a reduced lattice and upsampled."""
    h, w = shape
    if cell <= WHITE_CELL:
        return (rng.random((h, w), dtype=np.float32) * np.float32(2.0) - 1.0).astype(np.float32)
    factor = int(min(max(round(float(cell) / REDUCED_DIVISOR), 1), 8))
    if factor <= 1:
        # Even cells just above the white-noise cutoff run on a half-size lattice:
        # the upsample keeps the same wavelength at a quarter of the cost.
        if cell > WHITE_CELL and min(h, w) >= 64 and w * h > 65_536:
            factor = 2
        else:
            return gradient_noise(shape, cell, rng)
    sh = max(2, (h + factor - 1) // factor)
    sw = max(2, (w + factor - 1) // factor)
    low = gradient_noise((sh, sw), cell / factor, rng)
    upsampled = resize(low, (w, h), Image.Resampling.BILINEAR)
    return np.clip(upsampled, -1.0, 1.0).astype(np.float32)


def _coarse_factor(shape: tuple[int, int], highest_cell: float) -> int:
    """Pick a power-of-two reduction for multi-octave noise on large images.

    The whole sum is computed on the smaller grid and upsampled once, instead of
    upsampling every octave to full size. The finest octave keeps at least 1.5 px
    of headroom on the coarse grid, so the result stays visually identical.
    """
    h, w = shape
    factor = 1
    if min(h, w) >= 128 and h * w >= 262_144:
        while (
            factor < 8 and highest_cell / (factor * 2.0) >= 1.5 and min(h, w) // (factor * 2) >= 64
        ):
            factor *= 2
    return factor


def fbm(
    shape: tuple[int, int],
    base_cell: float,
    octaves: int,
    rng: np.random.Generator,
    lacunarity: float = 2.0,
    gain: float = 0.5,
) -> np.ndarray:
    """Fractal Brownian motion of gradient noise, normalized to ~[-1, 1]."""
    h, w = int(shape[0]), int(shape[1])
    n = max(1, int(octaves))
    cell = float(base_cell)
    factor = _coarse_factor((h, w), cell / (lacunarity ** (n - 1)))
    sh = max(2, (h + factor - 1) // factor)
    sw = max(2, (w + factor - 1) // factor)
    total = np.zeros((sh, sw), dtype=np.float32)
    amplitude = 1.0
    coarse_cell = cell / factor
    norm = 0.0
    for _ in range(n):
        total += np.float32(amplitude) * _octave((sh, sw), coarse_cell, rng)
        norm += amplitude
        amplitude *= gain
        coarse_cell /= lacunarity
    total /= np.float32(max(norm, 1e-6))
    np.clip(total, -1.0, 1.0, out=total)
    if factor > 1:
        return resize(total, (w, h), Image.Resampling.BILINEAR)
    return total.astype(np.float32, copy=False)


def ridged(
    shape: tuple[int, int], base_cell: float, octaves: int, rng: np.random.Generator
) -> np.ndarray:
    """Ridged fractal noise in [0, 1] with sharp creases."""
    h, w = int(shape[0]), int(shape[1])
    n = max(1, int(octaves))
    cell = float(base_cell)
    factor = _coarse_factor((h, w), cell / (2.0 ** (n - 1)))
    sh = max(2, (h + factor - 1) // factor)
    sw = max(2, (w + factor - 1) // factor)
    total = np.zeros((sh, sw), dtype=np.float32)
    amplitude = 1.0
    coarse_cell = cell / factor
    norm = 0.0
    for _ in range(n):
        noise = _octave((sh, sw), coarse_cell, rng)
        np.abs(noise, out=noise)
        np.subtract(np.float32(1.0), noise, out=noise)
        total += np.float32(amplitude) * noise
        norm += amplitude
        amplitude *= 0.5
        coarse_cell /= 2.0
    total /= np.float32(max(norm, 1e-6))
    np.clip(total, 0.0, 1.0, out=total)
    if factor > 1:
        return resize(total, (w, h), Image.Resampling.BILINEAR)
    return total.astype(np.float32, copy=False)


def value_noise_small(shape: tuple[int, int], rng: np.random.Generator) -> np.ndarray:
    """White noise in [0, 1) used for grain and speckle."""
    return rng.random((int(shape[0]), int(shape[1])), dtype=np.float32)


def periodic1d(theta: np.ndarray, rng: np.random.Generator, harmonics: int = 3) -> np.ndarray:
    """Deterministic periodic 1D noise from summed harmonics, in [-1, 1]."""
    out = np.zeros_like(theta, dtype=np.float32)
    norm = 0.0
    for k in range(1, harmonics + 1):
        phase = float(rng.uniform(0.0, 2.0 * np.pi))
        amp = 1.0 / k
        out += np.float32(amp) * np.sin(np.float32(k) * theta + np.float32(phase))
        norm += amp
    return np.clip(out / np.float32(max(norm, 1e-6)), -1.0, 1.0).astype(np.float32)
