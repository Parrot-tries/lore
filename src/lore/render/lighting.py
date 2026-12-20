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
    gy, gx = np.gradient(height.astype(np.float32, copy=False) * np.float32(relief))
    inv = np.float32(1.0) / np.sqrt(gx * gx + gy * gy + np.float32(1.0))
    gx *= -inv
    gy *= -inv
    return gx, gy, inv


def _ndotl(
    nx: np.ndarray, ny: np.ndarray, nz: np.ndarray, light_dir: tuple[float, float, float]
) -> np.ndarray:
    lx, ly, lz = _unit(light_dir)
    out = nx * lx
    out += ny * ly
    out += nz * lz
    return out


def _shade_from(
    nx: np.ndarray, ny: np.ndarray, nz: np.ndarray, light_dir: tuple[float, float, float]
) -> np.ndarray:
    out = _ndotl(nx, ny, nz, light_dir)
    return np.clip(out, 0.0, 1.0, out=out).astype(np.float32, copy=False)


def _specular_from(
    nx: np.ndarray,
    ny: np.ndarray,
    nz: np.ndarray,
    polish: np.ndarray,
    light_dir: tuple[float, float, float],
) -> np.ndarray:
    _, _, lz = _unit(light_dir)
    ndotl = _ndotl(nx, ny, nz, light_dir)
    rz = ndotl * np.float32(2.0) * nz - lz
    np.clip(rz, 0.0, 1.0, out=rz)
    rz **= np.float32(SPECULAR_POWER)
    rz *= np.clip(polish, 0.0, 1.0)
    return rz.astype(np.float32, copy=False)


def shade_map(
    height: np.ndarray, px: float = 1.0, light_dir: tuple[float, float, float] = DEFAULT_LIGHT
) -> np.ndarray:
    """Return Lambert shading values for a heightmap in [0, 1]."""
    nx, ny, nz = _normals(height, RELIEF_PX * px)
    return _shade_from(nx, ny, nz, light_dir)


def specular_map(
    height: np.ndarray,
    polish: np.ndarray,
    px: float = 1.0,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
) -> np.ndarray:
    """Return specular highlights scaled by a polish map (0..1)."""
    nx, ny, nz = _normals(height, RELIEF_PX * px)
    return _specular_from(nx, ny, nz, polish, light_dir)


def apply(
    rgb: np.ndarray,
    height: np.ndarray,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
    strength: float = 0.3,
    polish: np.ndarray | None = None,
    px: float = 1.0,
    *,
    shade: np.ndarray | None = None,
) -> np.ndarray:
    """Apply Lambert shading and optional specular highlights to rgb.

    Pass ``shade`` to reuse a shading map that was already computed for ``height``.
    """
    normals: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
    if shade is None or polish is not None:
        normals = _normals(height, RELIEF_PX * px)
    if shade is None:
        assert normals is not None
        shade = _shade_from(*normals, light_dir)
    delta = shade - np.float32(shade.mean())
    delta *= np.float32(strength)
    delta += np.float32(1.0)
    out = rgb * delta[..., None]
    if polish is not None:
        assert normals is not None
        spec = _specular_from(*normals, polish, light_dir)
        spec *= np.float32(SPECULAR_GAIN)
        out += spec[..., None]
    np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32, copy=False)


def apply_delta(
    rgb: np.ndarray,
    height_before: np.ndarray,
    height_after: np.ndarray,
    light_dir: tuple[float, float, float] = DEFAULT_LIGHT,
    strength: float = 0.3,
    polish: np.ndarray | None = None,
    px: float = 1.0,
    *,
    shade_before: np.ndarray | None = None,
) -> np.ndarray:
    """Apply only the shading change between two heightmaps, plus polish specular.

    Pass ``shade_before`` to reuse the shading map of ``height_before``.
    """
    before = shade_map(height_before, px, light_dir) if shade_before is None else shade_before
    nx, ny, nz = _normals(height_after, RELIEF_PX * px)
    after = _shade_from(nx, ny, nz, light_dir)
    after -= before
    after *= np.float32(strength)
    after += np.float32(1.0)
    out = rgb * after[..., None]
    if polish is not None:
        spec = _specular_from(nx, ny, nz, polish, light_dir)
        spec *= np.float32(SPECULAR_GAIN)
        out += spec[..., None]
    np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32, copy=False)
