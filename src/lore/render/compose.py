"""Render pipeline orchestration: surfaces to dithering and PNG output."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin

from lore import __version__
from lore.color.palette import Palette
from lore.config import Config, EffectsConfig
from lore.model.stress import StressEvent
from lore.model.wear import WearState
from lore.render import dust, guard, kintsugi, lighting, moss, pits, rings, surfaces, wear_layer
from lore.render.noise import resize
from lore.rng import derive

VIGNETTE_DARK = 0.06
VIGNETTE_LIGHT = 0.04


@dataclass(frozen=True)
class EffectFlags:
    """On/off switches for each wear effect."""

    desire_paths: bool = True
    coffee_rings: bool = True
    click_pits: bool = True
    dust: bool = True
    moss: bool = True
    kintsugi: bool = True

    @classmethod
    def from_effects(cls, effects: EffectsConfig) -> EffectFlags:
        """Build flags from the effects configuration section."""
        return cls(
            desire_paths=effects.desire_paths,
            coffee_rings=effects.coffee_rings,
            click_pits=effects.click_pits,
            dust=effects.dust,
            moss=effects.moss,
            kintsugi=effects.kintsugi,
        )


@dataclass(frozen=True)
class RenderRequest:
    """Everything the pure renderer needs besides wear, palette and events."""

    width: int
    height: int
    style: str
    mode: str
    seed: int
    as_of_ts: int
    strength: float
    flags: EffectFlags
    max_moss_coverage: float
    legibility_budget: float
    safe_zones: tuple[tuple[float, float, float, float], ...]
    dust_level: float
    neglect: float
    heal_days: float = 3.0
    fast: bool = False
    safe_map: np.ndarray | None = None

    @classmethod
    def from_config(
        cls,
        cfg: Config,
        *,
        width: int,
        height: int,
        seed: int,
        as_of_ts: int,
        dust_level: float,
        neglect: float,
        style: str | None = None,
        mode: str | None = None,
        fast: bool = False,
    ) -> RenderRequest:
        """Build a render request from configuration and state."""
        e = cfg.effects
        return cls(
            width=int(width),
            height=int(height),
            style=style or cfg.render.style,
            mode=mode or cfg.render.mode,
            seed=int(seed),
            as_of_ts=int(as_of_ts),
            strength=float(e.strength),
            flags=EffectFlags.from_effects(e),
            max_moss_coverage=float(e.max_moss_coverage),
            legibility_budget=float(e.legibility_budget),
            safe_zones=tuple(e.safe_zones),
            dust_level=float(dust_level),
            neglect=float(neglect),
            heal_days=float(cfg.stress.heal_days),
            fast=bool(fast),
        )


def vignette_map(shape: tuple[int, int], mode: str) -> np.ndarray:
    """Return a multiplicative vignette map: 1 in the centre, darker at corners."""
    h, w = shape
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    radius = np.sqrt((xs * xs + ys * ys) / np.float32(2.0))
    depth = VIGNETTE_DARK if mode == "dark" else VIGNETTE_LIGHT
    return (1.0 - np.float32(depth) * radius * radius).astype(np.float32)


def dither_to_uint8(rgb: np.ndarray, seed: int) -> np.ndarray:
    """Add triangular +-1 LSB dither and quantize to 8-bit RGB."""
    h, w = rgb.shape[:2]
    rng = derive(seed, "dither")
    u1 = rng.random((h, w), dtype=np.float32)
    u2 = rng.random((h, w), dtype=np.float32)
    tri = ((u1 + u2 - 1.0) / 255.0)[..., None]
    out = np.clip(np.round((rgb + tri) * 255.0), 0, 255).astype(np.uint8)
    return out


def render_wallpaper(
    req: RenderRequest,
    wear: WearState,
    palette: Palette,
    events: list[StressEvent],
) -> Image.Image:
    """Render the full wallpaper pipeline and return an RGB PIL image."""
    width, height = int(req.width), int(req.height)
    if width < 8 or height < 8:
        raise ValueError("render size must be at least 8x8")
    if req.fast and min(width, height) >= 320:
        half = replace(req, width=width // 2, height=height // 2, fast=False, safe_map=None)
        small = render_wallpaper(half, wear, palette, events)
        return small.resize((width, height), Image.Resampling.BICUBIC)

    local = replace(req, safe_map=guard.safe_zone_map(width, height, req.safe_zones))
    shape = (height, width)
    px = height / 1080.0
    rng = derive(local.seed, "surface", local.style, local.mode)
    base, heightmap = surfaces.make_surface(local.style, local.mode, palette, (width, height), rng)
    surface_strength = 0.22 if local.mode == "dark" else 0.13
    base_shade = lighting.shade_map(heightmap, px)
    rgb = lighting.apply(base, heightmap, strength=surface_strength, px=px, shade=base_shade)

    if wear.maturity > 0.0:
        rgb, worn_height, polish = wear_layer.apply(rgb, heightmap, wear.traffic_w, palette, local)
        rgb = lighting.apply_delta(
            rgb,
            heightmap,
            worn_height,
            strength=surface_strength * 1.5,
            polish=polish,
            px=px,
            shade_before=base_shade,
        )
        heightmap = worn_height
        rgb = rings.apply(rgb, wear.dwell_w, palette, local)
        rgb, heightmap = pits.apply(
            rgb, heightmap, wear.clicks_w, local, px, shade_before=lighting.shade_map(heightmap, px)
        )

    rgb = dust.apply(rgb, wear.traffic_w, palette, local, px)
    rgb = moss.apply(rgb, palette, local, px)
    rgb = kintsugi.apply(
        rgb, events, palette, local, as_of_ts=local.as_of_ts, heal_days=local.heal_days
    )
    rgb *= vignette_map(shape, local.mode)[..., None]
    rgb = guard.enforce(rgb, local.legibility_budget, px=px)
    uint8 = dither_to_uint8(np.clip(rgb, 0.0, 1.0), local.seed)
    return Image.fromarray(uint8, "RGB")


def save_png(img: Image.Image, path: Path | str, *, seed: int, as_of: str) -> Path:
    """Write an RGB PNG atomically with Lore metadata and no personal data."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    info = PngImagePlugin.PngInfo()
    info.add_text("lore:version", __version__)
    info.add_text("lore:seed", str(int(seed)))
    info.add_text("lore:as_of", str(as_of))
    temp = target.with_name(target.name + ".tmp")
    img.convert("RGB").save(temp, format="PNG", optimize=True, pnginfo=info)
    temp.replace(target)
    return target


def render_fast_preview(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize an image to an exact preview size."""
    return img.resize(size, Image.Resampling.BICUBIC) if img.size != size else img


__all__ = [
    "EffectFlags",
    "RenderRequest",
    "dither_to_uint8",
    "render_fast_preview",
    "render_wallpaper",
    "resize",
    "save_png",
    "vignette_map",
]
