"""Cross-effect render invariants: legibility, palette lightness, monotonic wear, zones."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from lore.color.oklab import srgb_to_oklab
from lore.color.palette import palette_from_hue
from lore.model.grids import GRID_H, GRID_W, gaussian_blur
from lore.model.wear import WearState
from lore.render.compose import EffectFlags, RenderRequest, render_wallpaper, save_png
from lore.render.guard import luminance, max_tile_std
from lore.render.surfaces import make_surface
from lore.render.wear_layer import apply as wear_apply
from lore.rng import derive

DATE = "2024-01-01"


def _band_wear(level: float) -> WearState:
    traffic = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    traffic[40:100, 16:240] = level
    zeros = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    return WearState(
        traffic=traffic, dwell=zeros.copy(), clicks=zeros.copy(), maturity=1.0, as_of=DATE
    )


def _wear_req(width: int = 320, height: int = 180, **overrides) -> RenderRequest:
    data = {
        "width": width,
        "height": height,
        "style": "slate",
        "mode": "dark",
        "seed": 7,
        "as_of_ts": 1_700_000_000,
        "strength": 1.0,
        "flags": EffectFlags(
            desire_paths=True,
            coffee_rings=False,
            click_pits=False,
            dust=False,
            moss=False,
            kintsugi=False,
        ),
        "max_moss_coverage": 0.35,
        "legibility_budget": 0.085,
        "safe_zones": (),
        "dust_level": 0.0,
        "neglect": 0.0,
    }
    data.update(overrides)
    return RenderRequest(**data)


def _mean_lightness(img: np.ndarray) -> float:
    rgb = img.astype(np.float64) / 255.0
    return float(srgb_to_oklab(rgb.reshape(-1, 3))[:, 0].mean())


def _tile_for(height: int) -> int:
    return max(8, int(round(64 * height / 1080.0)))


def test_pristine_dark_render_respects_legibility_budget(palette) -> None:
    req = _wear_req(
        480, 270, flags=EffectFlags(False, False, False, False, False, False), strength=0.8
    )
    img = np.asarray(render_wallpaper(req, WearState.pristine(DATE), palette, []))
    assert max_tile_std(img.astype(np.float32) / 255.0, _tile_for(270)) <= 0.085 * 1.15
    assert 0.17 <= _mean_lightness(img) <= 0.27


def test_pristine_light_render_respects_legibility_budget() -> None:
    light = palette_from_hue(250.0, "light", 0.09, as_of=DATE)
    req = _wear_req(
        480,
        270,
        mode="light",
        flags=EffectFlags(False, False, False, False, False, False),
        strength=0.8,
    )
    img = np.asarray(render_wallpaper(req, WearState.pristine(DATE), light, []))
    assert max_tile_std(img.astype(np.float32) / 255.0, _tile_for(270)) <= 0.085 * 1.15
    assert 0.88 <= _mean_lightness(img) <= 0.98


def test_all_styles_and_modes_land_in_lightness_range() -> None:
    ranges = {"dark": (0.17, 0.27), "light": (0.88, 0.98)}
    for mode, (lo, hi) in ranges.items():
        light = palette_from_hue(250.0, mode, 0.09, as_of=DATE)
        for style in ("slate", "paper", "concrete", "oak"):
            rng = derive(7, "surface", style, mode)
            base, _ = make_surface(style, mode, light, (160, 90), rng)
            lightness = float(srgb_to_oklab(base.astype(np.float64))[..., 0].mean())
            assert lo - 0.02 <= lightness <= hi + 0.02, (style, mode, lightness)


def test_more_traffic_means_more_worn_pixels(palette) -> None:
    base = np.asarray(render_wallpaper(_wear_req(), _band_wear(0.0), palette, []), dtype=np.int16)
    counts = []
    for level in (0.45, 0.6, 0.75, 0.95):
        img = np.asarray(
            render_wallpaper(_wear_req(), _band_wear(level), palette, []), dtype=np.int16
        )
        diff = np.abs(img - base).max(axis=-1) > 1
        counts.append(int(diff.sum()))
        inside = diff[60:100, 40:220].mean()
        outside = diff[0:20, 0:320].mean()
        assert inside > 0.05, (level, float(inside))
        assert inside > outside * 5, (level, float(inside), float(outside))
    assert all(a < b for a, b in zip(counts, counts[1:], strict=False))


def test_effects_fade_inside_safe_zone(palette) -> None:
    rgb = np.full((270, 480, 3), 0.25, dtype=np.float32)
    height = np.full((270, 480), 0.5, dtype=np.float32)
    wear = _band_wear(0.95)
    req = _wear_req(
        480,
        270,
        safe_zones=((0.02, 0.04, 0.22, 0.60),),
        flags=EffectFlags(
            desire_paths=True,
            coffee_rings=True,
            click_pits=True,
            dust=False,
            moss=False,
            kintsugi=False,
        ),
        dust_level=0.0,
    )
    out, h_out, polish = wear_apply(rgb, height, wear.traffic_w, palette, req)
    delta = np.abs(out - rgb).mean(axis=-1)
    inside = float(
        delta[int(0.08 * 270) : int(0.55 * 270), int(0.05 * 480) : int(0.19 * 480)].mean()
    )
    outside = float(
        delta[int(0.08 * 270) : int(0.55 * 270), int(0.40 * 480) : int(0.60 * 480)].mean()
    )
    assert outside > 0.002
    assert inside <= outside * 0.4 + 1e-4
    assert h_out.shape == height.shape
    assert polish.shape == height.shape


def test_dust_fades_inside_safe_zone(palette) -> None:
    from lore.render import dust

    rgb = np.full((270, 480, 3), 0.2, dtype=np.float32)
    flags = EffectFlags(False, False, False, True, False, False)
    zeros = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    req_zone = _wear_req(
        480, 270, safe_zones=((0.02, 0.04, 0.22, 0.60),), dust_level=1.0, flags=flags, strength=1.0
    )
    req_free = _wear_req(480, 270, safe_zones=(), dust_level=1.0, flags=flags, strength=1.0)
    with_zone = dust.apply(rgb, zeros, palette, req_zone, 270 / 1080.0)
    free = dust.apply(rgb, zeros, palette, req_free, 270 / 1080.0)
    suppressed = (free - with_zone).mean(axis=-1)
    inside = float(
        suppressed[int(0.08 * 270) : int(0.55 * 270), int(0.05 * 480) : int(0.19 * 480)].mean()
    )
    outside = float(
        suppressed[int(0.08 * 270) : int(0.55 * 270), int(0.40 * 480) : int(0.60 * 480)].mean()
    )
    assert inside > 0.002
    assert outside <= inside * 0.25 + 1e-4


def test_wear_band_luminance_and_grain_variance(palette) -> None:
    rng = derive(7, "surface", "slate", "dark")
    base, height = make_surface("slate", "dark", palette, (480, 270), rng)
    req = _wear_req(480, 270, strength=1.0)
    wear = _band_wear(0.95)
    _, height_worn, _ = wear_apply(base, height, wear.traffic_w, palette, req)
    inside = (slice(90, 170), slice(50, 210))
    outside = (slice(8, 40), slice(50, 210))
    hp_base = height - gaussian_blur(height, 1.0)
    hp_worn = height_worn - gaussian_blur(height_worn, 1.0)
    var_outside = float(hp_worn[outside].var())
    assert float(hp_worn[inside].var()) <= var_outside * 0.60
    assert float(hp_worn[inside].var()) <= float(hp_base[inside].var()) * 0.60
    clean = np.asarray(
        render_wallpaper(_wear_req(480, 270, strength=1.0), _band_wear(0.0), palette, []),
        dtype=np.float32,
    )
    worn_img = np.asarray(
        render_wallpaper(_wear_req(480, 270, strength=1.0), wear, palette, []), dtype=np.float32
    )
    luma_clean = float(luminance(clean / 255.0)[inside].mean())
    luma_worn = float(luminance(worn_img / 255.0)[inside].mean())
    relative = abs(luma_worn - luma_clean) / luma_clean
    assert 0.01 <= relative <= 0.08, relative


def test_full_wear_render_stays_within_budget(palette, make_req) -> None:
    req = make_req(
        320,
        180,
        flags=EffectFlags(),
        strength=0.9,
        neglect=0.5,
        dust_level=0.5,
    )
    img = np.asarray(render_wallpaper(req, _band_wear(0.6), palette, []), dtype=np.float32) / 255.0
    budget = float(req.legibility_budget)
    assert max_tile_std(img, _tile_for(180)) <= budget * 1.15


def test_png_metadata_has_no_home_paths(tmp_path: Path, palette, make_req) -> None:
    req = make_req(160, 90)
    img = render_wallpaper(req, WearState.pristine(DATE), palette, [])
    out = save_png(img, tmp_path / "w.png", seed=42, as_of=DATE)
    with Image.open(out) as loaded:
        payload = " ".join([str(k) + "=" + str(v) for k, v in loaded.info.items()])
    assert str(tmp_path) not in payload
    assert "lore:version" in payload
    assert "lore:seed=42" in payload
