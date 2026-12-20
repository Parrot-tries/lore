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
PIT_LIGHT_STRENGTH = 0.22


def apply(
    rgb: np.ndarray,
    height: np.ndarray,
    clicks_w: np.ndarray,
    req: RenderRequest,
    px: float,
    *,
    shade_before: np.ndarray | None = None,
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
    before = lighting.shade_map(height, px) if shade_before is None else shade_before
    after = lighting.shade_map(new_height, px)
    after -= before
    after *= np.float32(PIT_LIGHT_STRENGTH)
    after += np.float32(1.0)
    # Same as relighting with lighting.apply_delta(strength=0.22) and then dividing
    # by the original rgb, but done in place without a second full-size RGB multiply.
    out = rgb * after[..., None]
    np.clip(out, 0.0, 1.0, out=out)
    out /= np.maximum(rgb, np.float32(1e-4))
    np.clip(out, 1.0 - MAX_LUMA_CHANGE, 1.0 + MAX_LUMA_CHANGE, out=out)
    out *= rgb
    np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32, copy=False), new_height
