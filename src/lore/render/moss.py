"""Moss: tufted green growth from the borders inward with neglect."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np

from lore.color.oklab import clamp_oklch_to_srgb, oklab_to_oklch, srgb_to_oklab
from lore.color.palette import Palette, tint_hue
from lore.model.grids import gaussian_blur
from lore.render import lighting
from lore.render.guard import zone_map
from lore.render.noise import fbm, resize, ridged, smoothstep
from lore.rng import derive

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

MIN_NEGLECT = 0.08
EDGE_BAND = 0.12
CORNER_BAND = 0.12
SEED_POOL = 64
MAX_SEEDS = 10
COLOR_LEVELS = 16


def moss_target(neglect: float, max_coverage: float) -> float:
    """Return the target moss area fraction for a neglect value."""
    value = float(np.clip(neglect, 0.0, 1.0))
    if value < MIN_NEGLECT:
        return 0.0
    return float(np.clip(max_coverage, 0.0, 1.0) * (value**1.2))


def _pick_seeds(seed: int, neglect: float) -> list[tuple[float, float]]:
    rng = derive(seed, "moss", "seeds")
    count = 6 + int(round(4.0 * float(np.clip(neglect, 0.0, 1.0))))
    count = min(count, MAX_SEEDS)
    pool: list[tuple[float, float, float]] = []
    for _ in range(SEED_POOL):
        edge = int(rng.integers(0, 4))
        along = float(rng.uniform(0.0, 1.0))
        depth = float(rng.uniform(0.0, EDGE_BAND))
        if edge == 0:
            x, y = along, depth
        elif edge == 1:
            x, y = 1.0 - depth, along
        elif edge == 2:
            x, y = along, 1.0 - depth
        else:
            x, y = depth, along
        corner = min(x, 1.0 - x) < CORNER_BAND and min(y, 1.0 - y) < CORNER_BAND
        pool.append((x, y, 3.0 if corner else 1.0))
    weights = np.array([item[2] for item in pool], dtype=np.float64)
    weights /= weights.sum()
    chosen = rng.choice(len(pool), size=count, replace=True, p=weights)
    return [(pool[int(i)][0], pool[int(i)][1]) for i in chosen]


def build_texture(shape: tuple[int, int], seed: int, px: float) -> np.ndarray:
    """Return the moss texture map in [0, 1] (fine fur plus clumps)."""
    fur = (fbm(shape, 6.0 * px, 3, derive(seed, "moss", "fur")) + 1.0) * 0.5
    clump = (fbm(shape, 28.0 * px, 3, derive(seed, "moss", "clump")) + 1.0) * 0.5
    return np.clip(0.55 * clump + 0.45 * fur, 0.0, 1.0).astype(np.float32)


def build_mask(
    shape: tuple[int, int], seed: int, neglect: float, max_coverage: float, px: float
) -> tuple[np.ndarray, float]:
    """Return (m_raw, target_coverage) at full image shape."""
    h, w = shape
    target = moss_target(neglect, max_coverage)
    if target <= 0.0:
        return np.zeros((h, w), dtype=np.float32), 0.0
    wh = max(16, h // 4)
    ww = max(16, w // 4)
    seeds = _pick_seeds(seed, neglect)
    xs = ((np.arange(ww, dtype=np.float32) + 0.5) / ww)[None, :]
    ys = ((np.arange(wh, dtype=np.float32) + 0.5) / wh)[:, None]
    aspect = np.float32(w / max(h, 1))
    nearest: np.ndarray = np.full((wh, ww), np.inf, dtype=np.float32)
    for sx, sy in seeds:
        di = np.sqrt(((xs - np.float32(sx)) * aspect) ** 2 + (ys - np.float32(sy)) ** 2)
        nearest = np.minimum(nearest, di.astype(np.float32))
    warp = fbm((wh, ww), max(180.0 * px / 4.0, 2.0), 3, derive(seed, "moss", "warp"))
    warped = np.maximum(nearest + warp * np.float32(0.08), 0.0)
    peak = float(warped.max()) if warped.size else 0.0
    d_max = peak if peak > 1e-6 else 1.0
    order = np.clip(warped / d_max, 0.0, 1.0)
    ridge = ridged((wh, ww), max(30.0 * px / 4.0, 2.0), 3, derive(seed, "moss", "ridge"))
    order = order + np.float32(0.30) * ridge

    # Calibrate the threshold by bisection so the area with mask > 0.5 equals the target.
    lo = float(order.min())
    hi = float(order.max())
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        fraction = float((order < mid).mean())
        if fraction < target:
            lo = mid
        else:
            hi = mid
    threshold = 0.5 * (lo + hi)
    mask_small = 1.0 - smoothstep(threshold - 0.04, threshold + 0.04, order)
    mask = np.clip(resize(mask_small.astype(np.float32), (w, h)), 0.0, 1.0)
    return mask.astype(np.float32), target


@lru_cache(maxsize=32)
def color_table(seed: int, palette: Palette, mode: str) -> np.ndarray:
    """Return a (COLOR_LEVELS+1, 3) ramp of moss colors in OKLCH."""
    rng = derive(seed, "moss", "color")
    hue = (125.0 + float(rng.uniform(-12.0, 12.0))) % 360.0
    accent_hue = float(oklab_to_oklch(srgb_to_oklab(palette.rgb("accent")))[2])
    hue = tint_hue(hue, accent_hue, 0.10)
    table = np.zeros((COLOR_LEVELS + 1, 3), dtype=np.float32)
    for i in range(COLOR_LEVELS + 1):
        t = i / COLOR_LEVELS
        lightness = 0.28 + 0.18 * t if mode == "dark" else 0.42 + 0.16 * t
        chroma = 0.07 + 0.05 * t
        rgb = np.clip(np.asarray(clamp_oklch_to_srgb(lightness, chroma, hue)).reshape(3), 0.0, 1.0)
        table[i] = rgb.astype(np.float32)
    return table


def _central_attenuation(shape: tuple[int, int]) -> np.ndarray:
    h, w = shape
    ys = (np.arange(h, dtype=np.float32) + 0.5) / h
    xs = (np.arange(w, dtype=np.float32) + 0.5) / w
    inside = (
        (ys[:, None] >= 0.25)
        & (ys[:, None] <= 0.75)
        & (xs[None, :] >= 0.25)
        & (xs[None, :] <= 0.75)
    ).astype(np.float32)
    soft = gaussian_blur(inside, max(2.0, h / 180.0))
    return (1.0 - 0.6 * np.clip(soft, 0.0, 1.0)).astype(np.float32)


def apply(rgb: np.ndarray, palette: Palette, req: RenderRequest, px: float) -> np.ndarray:
    """Composite moss over rgb; returns the updated image."""
    if not req.flags.moss or req.strength <= 0.0 or req.neglect < MIN_NEGLECT:
        return rgb
    h, w = rgb.shape[:2]
    mask, target = build_mask((h, w), req.seed, req.neglect, req.max_moss_coverage, px)
    if target <= 0.0:
        return rgb
    # Texture is built at half resolution and upsampled: it is low-frequency, and this
    # keeps the 1080p pipeline near its time budget.
    coarse = (max(16, (h + 1) // 2), max(16, (w + 1) // 2))
    texture = np.clip(resize(build_texture(coarse, req.seed, px * 0.5), (w, h)), 0.0, 1.0)
    attenuation = zone_map(req, (h, w))
    central = _central_attenuation((h, w))
    alpha = texture * np.float32(0.55)
    alpha += np.float32(0.45)
    alpha *= mask
    alpha *= np.float32(0.85 * req.strength)
    alpha *= attenuation
    alpha *= central
    np.clip(alpha, 0.0, 1.0, out=alpha)
    table = color_table(req.seed, palette, req.mode)
    indices = texture * np.float32(COLOR_LEVELS)
    np.clip(indices, 0.0, COLOR_LEVELS, out=indices)
    moss_rgb = table[indices.astype(np.int32)]
    shade = lighting.shade_map(texture, px * 0.6)
    shade -= np.float32(shade.mean())
    shade *= np.float32(0.30)
    shade += np.float32(1.0)
    moss_rgb *= shade[..., None]
    np.clip(moss_rgb, 0.0, 1.0, out=moss_rgb)
    out = moss_rgb - rgb
    out *= alpha[..., None]
    out += rgb
    np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32, copy=False)
