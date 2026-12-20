"""Dust: soft warm-gray accumulation in untouched, edge-heavy regions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from lore.color.palette import Palette
from lore.model.grids import gaussian_blur
from lore.render.guard import zone_map
from lore.render.noise import fbm, resize, smoothstep, value_noise_small
from lore.render.surfaces import edge_distance
from lore.rng import derive

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

DARK_DUST = (0.60, 0.58, 0.55)
LIGHT_DUST = (0.55, 0.53, 0.50)


def apply(
    rgb: np.ndarray, traffic_w: np.ndarray, palette: Palette, req: RenderRequest, px: float
) -> np.ndarray:
    """Blend dust into untouched regions; returns the updated rgb image."""
    del palette  # dust is neutral; kept for a uniform effect signature
    if not req.flags.dust or req.strength <= 0.0 or req.dust_level <= 0.0:
        return rgb
    h, w = rgb.shape[:2]
    attenuation = zone_map(req, (h, w))
    touched_small = gaussian_blur(np.clip(np.asarray(traffic_w, dtype=np.float32), 0.0, 1.0), 4.0)
    touched = np.clip(resize(touched_small, (w, h)), 0.0, 1.0)
    untouched = (1.0 - touched) ** 2
    edge = smoothstep(0.35, 0.75, edge_distance((h, w)))
    mask = untouched * (0.35 + 0.65 * edge)

    speck = value_noise_small((h, w), derive(req.seed, "dust", "speck"))
    speck = gaussian_blur(speck, 0.7 * px)
    threshold = float(np.percentile(speck, 88.0))
    speck = np.clip((speck - threshold) / max(1.0 - threshold, 1e-6), 0.0, 1.0)
    fog = (fbm((h, w), 140.0 * px, 4, derive(req.seed, "dust", "fog")) + 1.0) * 0.5
    dust_alpha = (
        np.float32(req.dust_level)
        * mask
        * (0.5 * fog + 0.5 * speck)
        * np.float32(0.55)
        * np.float32(req.strength)
        * attenuation
    )
    dust_alpha = np.clip(dust_alpha, 0.0, 1.0).astype(np.float32)
    color = np.array(DARK_DUST if req.mode == "dark" else LIGHT_DUST, dtype=np.float32)
    out = rgb * (1.0 - dust_alpha[..., None]) + color[None, None, :] * dust_alpha[..., None]
    return np.clip(out, 0.0, 1.0).astype(np.float32)
