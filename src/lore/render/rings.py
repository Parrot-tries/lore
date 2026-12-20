"""Coffee rings: faint ring stains where the pointer rested."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from lore.color.palette import Palette
from lore.model.grids import GRID_H, GRID_W, gaussian_blur
from lore.render.guard import zone_map
from lore.render.noise import periodic1d, smoothstep
from lore.rng import derive

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

RING_K = 7
RING_NMS_CELLS = 14
RING_MIN_VALUE = 0.18
MAX_ALPHA = 0.16


def find_hotspots(
    dwell_w: np.ndarray,
    k: int = RING_K,
    nms_radius: int = RING_NMS_CELLS,
    min_value: float = RING_MIN_VALUE,
) -> list[tuple[int, int, float]]:
    """Return up to k local maxima (col, row, value) of the blurred dwell grid."""
    blurred = gaussian_blur(np.asarray(dwell_w, dtype=np.float32), 2.0)
    work = blurred.copy()
    h, w = work.shape
    ys, xs = np.ogrid[:h, :w]
    found: list[tuple[int, int, float]] = []
    for _ in range(max(0, k)):
        index = int(np.argmax(work))
        cy, cx = divmod(index, w)
        value = float(work[cy, cx])
        if value < min_value:
            break
        found.append((cx, cy, value))
        suppressed = (xs - cx) ** 2 + (ys - cy) ** 2 <= nms_radius**2
        work[suppressed] = -1.0
    return found


def ring_alpha(
    dist: np.ndarray,
    theta: np.ndarray,
    radius: float,
    width: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Return the ring alpha profile at radial distance dist and angle theta."""
    wobble = periodic1d(theta * 3.0, rng, 3)
    wobbled = radius * (1.0 + 0.035 * wobble)
    d = dist - wobbled
    profile = np.exp(-((d / width) ** 2)) * (1.0 + 0.6 * np.clip(d / width, -1.0, 1.0))
    return profile.astype(np.float32)


def apply(rgb: np.ndarray, dwell_w: np.ndarray, palette: Palette, req: RenderRequest) -> np.ndarray:
    """Draw coffee rings from dwell hotspots; returns the updated rgb image."""
    if not req.flags.coffee_rings or req.strength <= 0.0:
        return rgb
    hotspots = find_hotspots(dwell_w)
    if not hotspots:
        return rgb
    h, w = rgb.shape[:2]
    px = h / 1080.0
    attenuation = zone_map(req, (h, w))
    accent = palette.rgb("accent").astype(np.float32).reshape(3)
    ring_color = accent * np.float32(0.72 if req.mode == "dark" else 0.85)
    out = rgb.copy()
    for index, (cx, cy, value) in enumerate(hotspots):
        center_x = (cx + 0.5) / GRID_W * w
        center_y = (cy + 0.5) / GRID_H * h
        radius = (22.0 + 46.0 * value) * px
        width = (2.2 + 2.0 * value) * px
        rng = derive(req.seed, "ring", index)
        reach = int(radius * 1.15 + 4.0 * width) + 2
        x0 = max(0, int(center_x - reach))
        x1 = min(w, int(center_x + reach) + 1)
        y0 = max(0, int(center_y - reach))
        y1 = min(h, int(center_y + reach) + 1)
        if x1 <= x0 or y1 <= y0:
            continue
        xs = np.arange(x0, x1, dtype=np.float32)[None, :] - np.float32(center_x)
        ys = np.arange(y0, y1, dtype=np.float32)[:, None] - np.float32(center_y)
        dist = np.sqrt(xs * xs + ys * ys) + np.float32(1e-6)
        theta = np.arctan2(ys, xs)
        profile = ring_alpha(dist, theta, radius, width, rng)
        interior = 0.25 * (1.0 - smoothstep(0.0, max(radius, 1e-3), dist))
        base_alpha = 0.05 + 0.10 * value
        alpha = (profile * 0.8 + interior * 0.3) * base_alpha
        alpha = alpha * np.float32(req.strength) * attenuation[y0:y1, x0:x1]
        alpha = np.clip(alpha, 0.0, MAX_ALPHA).astype(np.float32)
        region = out[y0:y1, x0:x1]
        blended = region * (1.0 - alpha[..., None] + alpha[..., None] * ring_color[None, None, :])
        out[y0:y1, x0:x1] = blended
    return np.clip(out, 0.0, 1.0).astype(np.float32)
