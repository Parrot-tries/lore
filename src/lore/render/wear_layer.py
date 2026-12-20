"""Desire paths: worn-smooth bands with polish, tint and a darker edge halo."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from lore.color.oklab import clamp_oklch_to_srgb, oklab_to_oklch, srgb_to_oklab
from lore.color.palette import Palette, tint_hue
from lore.model.grids import gaussian_blur
from lore.render.guard import zone_map
from lore.render.noise import resize, smoothstep

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

# Tuned so the rendered band stays inside the 1-8% luminance acceptance window.
DARK_LIGHTEN = 0.016
DARK_MIX = 0.5
LIGHT_DARKEN = 0.020
HALO_DARKEN = 0.015
MIN_BAND_MIX = 0.0


def worn_color(rgb: np.ndarray, palette: Palette, mode: str) -> np.ndarray:
    """Return the worn color: lightness shifted and hue moved toward the accent."""
    mean_rgb = np.clip(rgb.reshape(-1, 3).mean(axis=0), 0.0, 1.0).astype(np.float64)
    lightness, chroma, hue = oklab_to_oklch(srgb_to_oklab(mean_rgb))
    accent_hue = float(oklab_to_oklch(srgb_to_oklab(palette.rgb("accent")))[2])
    new_hue = tint_hue(float(hue), accent_hue, 0.10)
    if mode == "dark":
        new_lightness = float(lightness) + DARK_LIGHTEN
        new_chroma = float(chroma) + 0.006
    else:
        new_lightness = float(lightness) - LIGHT_DARKEN
        new_chroma = float(chroma) + 0.006
    rgb_out = np.clip(
        np.asarray(clamp_oklch_to_srgb(new_lightness, new_chroma, new_hue)).reshape(3),
        0.0,
        1.0,
    )
    return rgb_out.astype(np.float32)


def apply(
    rgb: np.ndarray,
    height: np.ndarray,
    traffic_w: np.ndarray,
    palette: Palette,
    req: RenderRequest,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Apply desire-path wear; returns (rgb, new_height, polish)."""
    h, w = height.shape
    polish = np.zeros((h, w), dtype=np.float32)
    if not req.flags.desire_paths or req.strength <= 0.0:
        return rgb, height, polish
    px = h / 1080.0
    traffic = np.clip(resize(traffic_w.astype(np.float32), (w, h)), 0.0, 1.0)
    shaped = smoothstep(0.08, 0.85, traffic)
    weights = shaped * np.float32(req.strength)
    if weights.max() <= 0.0:
        return rgb, height, polish
    attenuation = zone_map(req, (h, w))
    t_map = weights * attenuation
    np.clip(t_map, 0.0, 1.0, out=t_map)
    smooth_height = gaussian_blur(height, 6.0 * px)
    # new_height = height * (1 - 0.55*t) + 0.12*t*smooth_height, built in place.
    new_height = np.float32(0.12) * smooth_height
    new_height -= height
    new_height *= t_map
    new_height += height
    new_height -= np.float32(0.55) * (t_map * height)
    np.clip(new_height, 0.0, 1.0, out=new_height)
    polish = t_map

    gy, gx = np.gradient(t_map)
    grad = gx * gx
    grad += gy * gy
    np.sqrt(grad, out=grad)
    rim = gaussian_blur(grad, 2.0 * px)
    rim /= np.float32(0.05)
    np.clip(rim, 0.0, 1.0, out=rim)

    worn = worn_color(rgb, palette, req.mode)
    mix = t_map * np.float32(0.5)
    out = worn[None, None, :] - rgb
    out *= mix[..., None]
    out += rgb
    rim *= np.float32(-HALO_DARKEN)
    rim += np.float32(1.0)
    out *= rim[..., None]
    np.clip(out, 0.0, 1.0, out=out)
    return out.astype(np.float32, copy=False), new_height.astype(np.float32, copy=False), polish
