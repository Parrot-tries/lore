"""Heightmap lighting: Lambert shading and polish-driven specular highlights."""

from __future__ import annotations

import numpy as np

DEFAULT_LIGHT = (-0.5, -0.6, 0.62)
RELIEF_PX = 6.0
SPECULAR_GAIN = 0.30
SPECULAR_POWER = 24.0


def _unit(vector: tuple[float, float, float]) -> np.ndarray:
    arr = np.asarray(vector, dtype=np.float32)
    return arr / np.float32(np.linalg.norm(arr))


def _normals(height: np.ndarray, relief: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    gy, gx = np.gradient(height.astype(np.float32) * np.float32(relief))
    inv = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    return -gx * inv, -gy * inv, inv


def shade_map(
    height: np.ndarray, px: float = 1.0, light_dir: tuple[float, float, float] = DEFAULT_LIGHT
) -> np.ndarray:
    """Return Lambert shading values for a heightmap in [0, 1]."""
    nx, ny, nz = _normals(height, RELIEF_PX * px)
    lx, ly, lz = _unit(light_dir)
    return np.clip(nx * lx + ny * ly + nz * lz, 0.0, 1.0).astype(np.float32)


def specular_map(
    height: np.ndarray,
    polish: np.ndarray,
    px: float = 1.0,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
) -> np.ndarray:
    """Return specular highlights scaled by a polish map (0..1)."""
    nx, ny, nz = _normals(height, RELIEF_PX * px)
    lx, ly, lz = _unit(light_dir)
    ndotl = nx * lx + ny * ly + nz * lz
    rz = 2.0 * ndotl * nz - lz
    spec = np.clip(rz, 0.0, 1.0) ** np.float32(SPECULAR_POWER)
    return (spec * np.clip(polish, 0.0, 1.0)).astype(np.float32)


def apply(
    rgb: np.ndarray,
    height: np.ndarray,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
    strength: float = 0.3,
    polish: np.ndarray | None = None,
    px: float = 1.0,
) -> np.ndarray:
    """Apply Lambert shading and optional specular highlights to rgb."""
    shade = shade_map(height, px, light_dir)
    delta = shade - np.float32(shade.mean())
    out = rgb * (1.0 + np.float32(strength) * delta)[..., None]
    if polish is not None:
        out = out + (SPECULAR_GAIN * specular_map(height, polish, px, light_dir))[..., None]
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def apply_delta(
    rgb: np.ndarray,
    height_before: np.ndarray,
    height_after: np.ndarray,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
    strength: float = 0.3,
    polish: np.ndarray | None = None,
    px: float = 1.0,
) -> np.ndarray:
    """Apply only the shading change between two heightmaps, plus polish specular."""
    before = shade_map(height_before, px, light_dir)
    after = shade_map(height_after, px, light_dir)
    out = rgb * (1.0 + np.float32(strength) * (after - before))[..., None]
    if polish is not None:
        out = out + (SPECULAR_GAIN * specular_map(height_after, polish, px, light_dir))[..., None]
    return np.clip(out, 0.0, 1.0).astype(np.float32)
