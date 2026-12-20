# Rendering

The renderer is a pure function: `render_wallpaper(req, wear, palette, events) -> PIL.Image`.
It reads no files, no clock and no environment. `RenderRequest` carries every knob.

## Pipeline

```
surface(style, mode) -> rgb, height
        |
lighting.apply(rgb, height)                       Lambert shading
        |
wear_layer.apply(rgb, height, traffic_w)          desire paths: erosion + tint + halo
lighting.apply_delta(rgb, old_h, new_h, polish)   shading change + weak specular
        |
rings.apply(rgb, dwell_w)                         coffee rings (max 7)
pits.apply(rgb, height, clicks_w)                 click pits + delta lighting
        |
dust.apply(rgb, traffic_w)                        dust in untouched regions
moss.apply(rgb, neglect)                          moss from the borders
kintsugi.apply(rgb, events, as_of_ts)             open cracks and gold seams
        |
vignette -> guard.enforce(budget) -> triangular dither -> 8-bit RGB
```

All effects multiply by the safe-zone map `Z` in [0.25, 1] (gold seams are only attenuated to
60%). The legibility guard runs last so nothing can bypass it.

## Formulas in plain words

- **Wear decay** (`model/wear.py`): for each layer, summed counts from days with data are
  multiplied by `0.5^(gap / half_life)` across gaps and from the last day to `as_of`. Then
  `x = log1p(S)`, `ref = percentile(x, 99.5)`, `w = clip(x / ref, 0, 1) * 0.95 * maturity`,
  blurred with sigma 1.2 cells. `maturity = 1 - exp(-active_hours / maturity_hours)`.
- **Desire paths** (`render/wear_layer.py`): upsample the traffic grid, apply
  `smoothstep(0.08, 0.85, T)` and `strength`. Height erodes:
  `h' = h * (1 - 0.55 T) + 0.12 T * blur(h, 6 px)`. Colour mixes 50% toward a worn variant
  (hue 10% toward the accent, lightness shifted) and a 1.5% dark rim follows the gradient.
- **Rings** (`render/rings.py`): blur dwell, take up to 7 non-suppressed maxima (radius 14
  cells, value >= 0.18), radius `(22 + 46 v) px`, width `(2.2 + 2.0 v) px`, radial profile
  `exp(-(d/w)^2)` with a 1.6x stronger outer edge, alpha capped at 0.16.
- **Pits** (`render/pits.py`): `pit = smoothstep(0.15, 0.9, clicks)`, `h -= 0.35 pit`, then a
  delta lighting pass.
- **Dust** (`render/dust.py`): `untouched = (1 - T)^2`, edge weighting
  `0.35 + 0.65 * smoothstep(0.35, 0.75, edge_distance)`, speckle above the 88th percentile of
  value noise, fog fBm at 140 px, alpha `dust_level * mask * (0.5 fog + 0.5 speck) * 0.55`.
- **Moss** (`render/moss.py`): target area `C = max_moss_coverage * neglect^1.2`, zero below
  neglect 0.08. Seeds on the border band (corners 3x), order by warped nearest-seed distance
  plus ridged noise, threshold calibrated by bisection so the area above 0.5 equals `C`.
  Texture `0.55 clump + 0.45 fur`; alpha `m * (0.45 + 0.55 tex) * 0.85`; central 50% box is
  weighted 0.4.
- **Kintsugi geometry** (`render/kintsugi.py`): origin on a seeded edge, main branch
  `round(40 + 140 severity)` steps of `0.006..0.010` of the diagonal, angle momentum 0.7 with
  Gaussian jitter, branching with probability `(0.06 + 0.06 severity) * 0.4^depth`, at most
  10 branches, depth 3, child length `0.55^(depth+1) * 0.6`. Stored with 4 decimals.
  Drawing is supersampled 3x up to 720p height and 2x above; the gold layer is box-reduced
  by that integer factor, the core and bevel masks use LANCZOS.
- **Gold healing**: total length `L`; gold covers the first `progress * L` of the ordered
  polylines. Width `(2.0 + 1.6 (1 - depth/4)) px` with 6% end tapers, colour lerped between
  `GOLD_DARK` and `GOLD_LIGHT` by 1D noise and normal-light dot product, additive glow
  blurred at `4 px`, at most 6 sparkle points. Events: most recent 24 plus every strong
  healed event; older ones at 40% opacity.
- **Legibility guard** (`render/guard.py`): tiles of `64 px * scale`; for tiles whose
  luminance std exceeds `budget`, blend toward a Gaussian-blurred copy with
  `k = clip((std - budget) / budget, 0, 1)`, feathered tiles, at most 2 iterations.
  The blur sigma is `max(4, 12 px * scale)` so the blended tile really falls under budget.
- **Dither**: `(u1 + u2 - 1) / 255` added before `round(x * 255)`.

## Measured numbers (this build)

Machine: Windows, CPython 3.12.10, numpy 2.5.5, Pillow 13, no GPU. Demo state = 120 days,
seed 7, persona coder, 3 stress events.

| Measurement | Value |
|---|---|
| `render_wallpaper` 1920x1080, demo state | 3.4 - 3.7 s (5 runs, median 3.47 s; budget 4.0 s) |
| `save_png` 1920x1080, demo state | 3.0 s, 2.10 MB file |
| `render_wallpaper` 1920x1080, pristine database | 1.0 - 1.2 s |
| Max 64 px tile luminance std, demo state | 0.0851 (budget 0.085, allowed 0.0978) |
| Max 64 px tile luminance std, pristine | 0.0127 |
| Demo of 120 days (simulation only) | 4.6 s |
| `docs/assets` total | 2.8 MB (hero 90 frames, 1.6 MB) |

The 4.0 s budget for 1920x1080 is **met**: median 3.47 s over 5 warmed runs, range
3.4-3.7 s. The first build missed it at 5.9-6.4 s; the changes below brought it under.

### What the profiling pass changed

A stage timer on the demo state showed the old 6 s split like this: `lighting.apply_delta`
1.0 s, `guard.enforce` 0.9 s, `kintsugi.apply` 0.9 s, `moss.apply` 0.8 s, `wear_layer.apply`
0.8 s, `dust.apply` 0.6 s, `pits.apply` 0.5 s, `surfaces.make_surface` 0.6 s. Fixes, all
pixel-equivalent or visually equivalent:

- **Multi-level Gaussian blur** (`model/grids.py`): large blurs halve the image repeatedly
  while the remaining sigma is at least 1 px and the coarse image stays at least 24 px.
  A 12 px guard blur runs at quarter size instead of half size. `_direct_blur` is unchanged.
- **Coarse-grid multi-octave noise** (`render/noise.py`): fBm and ridged sums on large images
  are computed on a half or quarter grid and upsampled once, instead of upsampling every
  octave to full size. Cells just above the white-noise cutoff run on a half-size lattice.
- **Kintsugi** (`render/kintsugi.py`): 3x supersampling up to 720p, 2x above. Gold is reduced
  by an integer box filter (`Image.reduce`) instead of a 5760x3240 LANCZOS resize; the
  dark core and bevel still use LANCZOS.
- **Shared shading maps** (`render/lighting.py`, `render/compose.py`): `shade_map` is
  computed once per heightmap and passed to `apply` / `apply_delta` through the optional
  `shade` and `shade_before` arguments. `pits.apply` takes `shade_before` the same way.
- **Guard** (`render/guard.py`): `tile_stds` is vectorised (pad, reshape, sum) instead of a
  nested Python loop over tiles.
- **In-place blending** in moss, dust, wear, pits and kintsugi: weight maps are built with
  in-place arithmetic and colour blends reuse their buffers, cutting temporary arrays.
- **Cached moss colour ramp**: `moss.color_table` is an `lru_cache` keyed by
  `(seed, palette, mode)`; `Palette` is frozen and hashable.

`--fast` still halves the internal resolution and upsamples for previews. The guard numbers
and every invariant below still hold after the changes; tests and assets were re-run.

Measured render at 3840x2160 was not run on this build; treat it as untested. Timings are
from one Windows machine with no GPU; a slower machine will land higher.

## Invariants checked in tests

- Guard: max tile std <= budget x 1.15 on a binary noise stress image and on full renders.
- Wear band: mean luminance change inside the band is between 1% and 8% (the tint constants
  are tuned for this window); high-pass height variance inside is at most 60% of outside.
- Moss: area fraction within 3% of the target at four neglect levels; monotonic; zero below
  0.08.
- Traffic: worn pixel count grows monotonically over four traffic levels.
- Safe zones: effect energy inside the zone is at most 40% of the same-sized region outside.
- Kintsugi: deterministic geometry, length grows with severity, gold pixel count grows
  monotonically with heal progress, no dark-core pixels remain at full heal.
- Determinism: same request twice -> identical pixel arrays and identical PNG bytes.

## Tuning knobs

| Knob | Where | Default |
|---|---|---|
| `effects.strength` | config | 0.8 |
| `effects.max_moss_coverage` | config | 0.35 |
| `effects.legibility_budget` | config | 0.085 |
| `effects.safe_zones` | config | icon column on the left |
| `model.half_life_*_days`, `maturity_hours`, `dust_full_days` | config | 60 / 45 / 30, 40, 30 |
| `render.style`, `render.mode` | config | `slate`, `dark` |
| `stress.heal_days` | config | 3 |
| `--fast` | `lore render` | off |
