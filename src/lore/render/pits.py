"""Click pits: tiny dimples where the pointer clicked a lot."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from lore.model.grids import gaussian_blur
from lore.render import lighting
from lore.render.guard import zone_map
from lore.render.noise import resize, smoothstep

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

PIT_DEPTH = 0.35
MAX_LUMA_CHANGE = 0.03


def apply(
    rgb: np.ndarray, height: np.ndarray, clicks_w: np.ndarray, req: RenderRequest, px: float
) -> tuple[np.ndarray, np.ndarray]:
    """Subtract pit depth and relight; returns (rgb, new_height)."""
    if not req.flags.click_pits or req.strength <= 0.0:
        return rgb, height
    h, w = height.shape
    blurred = gaussian_blur(np.asarray(clicks_w, dtype=np.float32), 0.6)
    clicks_img = np.clip(resize(blurred, (w, h)), 0.0, 1.0)
    pit = smoothstep(0.15, 0.9, clicks_img)
    attenuation = zone_map(req, (h, w))
    pit = pit * np.float32(req.strength) * attenuation
    if pit.max() <= 0.0:
        return rgb, height
    new_height = np.clip(height - np.float32(PIT_DEPTH) * pit, 0.0, 1.0).astype(np.float32)
    relit = lighting.apply_delta(rgb, height, new_height, strength=0.22, px=px)
    ratio = relit / np.maximum(rgb, np.float32(1e-4))
    capped = np.clip(ratio, 1.0 - MAX_LUMA_CHANGE, 1.0 + MAX_LUMA_CHANGE)
    out = np.clip(rgb * capped, 0.0, 1.0).astype(np.float32)
    return out, new_height
