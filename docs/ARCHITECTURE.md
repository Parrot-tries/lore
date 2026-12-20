# Architecture

Lore is a one-way pipeline. Sensors produce small batches, one repository stores them, pure
models turn them into state, a pure renderer turns state into pixels, and exporters write
local files. No module in `model/`, `render/`, `color/` or `export/` imports SQLite, a clock,
or an OS API.

```
 +-------------+     Batch      +----------------+     state      +------------------+
 | collectors  | ------------> |  store/repo.py  | ------------> | model/ wear      |
 | mouse       |   (drained     |  (only SQL)    |  decayed       | neglect, stress  |
 | window      |    by daemon)  |  SQLite + WAL  |  counts        | grids, categories|
 | health      |                +----------------+                +--------+---------+
 +------+------+                        ^                                  |
        |                               | add_*                            | WearState,
        |            +------------------+------------------+               | NeglectSample,
        +----------> |  collect/scheduler.py (Daemon)      |               | StressEvent
                     |  tick(): drain, health, stress,     |               v
                     |  render, export, apply              |   +--------------------+
                     +------------------+------------------+   |  render/ compose   |
                                        |                      |  surface -> light  |
                       stress readings  |                      |  wear -> rings ->  |
                     +------------------+                  +--> |  pits -> dust ->   |
                     | stress_sources   |                  |    |  moss -> kintsugi  |
                     | disk, git, cmd   |    palette       |    |  -> vignette ->    |
                     +------------------+   +---------+    |    |  guard -> dither   |
                                            | color/  |----+    +---------+----------+
                                            | palette |              | PIL image
                                            +---------+              v
                                                          +--------------------+
                                                          | render/timelapse   |
                                                          | compose/save_png   |
                                                          +---------+----------+
                                                                    |
                          +-----------------------------------------+---------+
                          |                                                   |
                +---------v---------+                               +---------v---------+
                | desktop/wallpaper |                               | export/ (9 themes)|
                | win32, osascript, |                               | JSON, CSS, VS Code|
                | gsettings, ...    |                               | terminal, ...     |
                +-------------------+                               +-------------------+
```

## Module responsibilities

| Module | Responsibility | Purity |
|---|---|---|
| `paths.py` | Config, data and cache directories; `LORE_HOME` override. | Paths only |
| `clock.py` | `Clock` protocol, `SystemClock`, `FakeClock`, date maths. | Injected |
| `rng.py` | `derive(seed, *labels)`: blake2b -> PCG64 generator. | Pure |
| `config.py` | Dataclasses, `DEFAULT_TOML`, validated `loads`/`load`. | Pure |
| `store/schema.py` | DDL and migrations (`PRAGMA user_version`). | SQL |
| `store/repo.py` | The only SQL in the project. Grids, apps, neglect, stress, rituals. | SQL |
| `model/grids.py` | 256x144 grid constants, Bresenham stamping, zlib pack/unpack, blur. | Pure |
| `model/wear.py` | Half-life decay accumulation, percentile normalisation, maturity. | Pure |
| `model/categories.py` | Process name -> one of 10 categories. | Pure |
| `model/neglect.py` | Neglect index EMA with easing caps; `NeglectSignals`. | Pure |
| `model/stress.py` | Hysteresis state machine (`step`), `heal_progress`. | Pure |
| `render/noise.py` | Gradient noise, fBm, ridged noise, periodic 1D noise, helpers. | Pure |
| `render/surfaces.py` | `slate`, `paper`, `concrete`, `oak` -> (rgb, height). | Pure |
| `render/lighting.py` | Lambert shading and polish specular from heightmaps. | Pure |
| `render/wear_layer.py` | Desire paths: erosion, tint, edge halo. | Pure |
| `render/rings.py` | Coffee rings from dwell hotspots (max 7, alpha <= 0.16). | Pure |
| `render/pits.py` | Click pits as small dimples. | Pure |
| `render/dust.py` | Dust in untouched, edge-heavy regions. | Pure |
| `render/moss.py` | Calibrated moss mask, tufted texture, OKLCH ramp. | Pure |
| `render/kintsugi.py` | Crack geometry generation and gold rendering. | Pure |
| `render/guard.py` | Safe-zone map and the legibility guard. | Pure |
| `render/compose.py` | `RenderRequest`, full pipeline, dither, `save_png`. | Pure |
| `render/timelapse.py` | Frame sampling, rendering and GIF assembly. | Pure |
| `color/oklab.py` | sRGB <-> OKLab <-> OKLCH, gamut clamp. | Pure |
| `color/contrast.py` | WCAG luminance, ratio, `ensure_contrast` nudge. | Pure |
| `color/palette.py` | Signature hue, smoothing, 16 ANSI colours, `Palette`. | Pure |
| `export/*` | Nine exporters and the registry; atomic writes. | Pure file output |
| `collect/base.py` | `Collector` protocol, `Batch`, `ActivityGate`. | Pure |
| `collect/mouse.py` | `pynput.mouse` listener -> coarse grids. No key APIs. | OS |
| `collect/window.py` | Foreground process -> category seconds. | OS |
| `collect/health.py` | Uptime, clutter counts, Trash size, disk fraction. | OS |
| `collect/stress_sources.py` | Disk pressure, git dirtiness, user commands. | OS |
| `collect/scheduler.py` | `Daemon.tick()` and `run_forever()`. | Injected clock |
| `desktop/wallpaper.py` | Wallpaper setters per platform, display size, pruning. | OS |
| `desktop/autostart.py` | systemd unit, launchd plist, Windows Run key (P2). | OS |
| `demo/simulate.py` | Deterministic personas written straight into a repo. | Injected clock |
| `cli.py` | argparse entrypoint for every subcommand. | Entry |

## Determinism contract

1. Every random draw comes from `derive(seed, *labels)` with `np.random.Generator` (PCG64).
   There is no module-level RNG and no call to `random` or `np.random.*` without a seed.
2. A render depends only on `RenderRequest` (width, height, style, mode, seed, as_of_ts,
   strength, flags, coverage cap, budget, safe zones, dust, neglect), the `WearState`, the
   `Palette`, and the list of `StressEvent`s. It does not read files, environment or time.
3. `FakeClock` and `LORE_HOME` make daemon tests, demos and timelapses reproducible.
4. `save_png` writes metadata only: `lore:version`, `lore:seed`, `lore:as_of`.

Tests: `tests/test_render_determinism.py` checks byte-identical PNG output, seed sensitivity,
healing over time, and metadata hygiene.

## How to add a collector

1. Create `src/lore/collect/yourthing.py` with `name`, `available() -> (ok, reason)`,
   `start()`, `stop()`, and `drain() -> Batch` that returns accumulated data and resets.
2. Return only allowed data: coarse grids, category seconds, or a scalar. Never raw names,
   paths, titles or coordinates.
3. Register it in `cli._build_daemon` behind a config flag in `PrivacyConfig`, and add a row
   in `lore doctor`.
4. Test it through a fake, never through real devices (`tests/test_collectors_fake.py`).

## How to add an effect

1. Create `src/lore/render/youreffect.py` with
   `apply(rgb, ..., req, ...) -> np.ndarray` (or `(rgb, height)`), pure and using only
   `derive(req.seed, ...)` for randomness.
2. Add a boolean to `EffectFlags` (`render/compose.py`) and `EffectsConfig` (`config.py`),
   plus a line in `DEFAULT_TOML`.
3. Call it in `render_wallpaper` before the vignette and the legibility guard, and respect
   `guard.zone_map(req, shape)`.
4. Add an invariant test in `tests/test_render_invariants.py` (monotonic response, budget
   bound, no-op when disabled).

## How to add an exporter

1. Create `src/lore/export/yourformat.py` with `name`, `filename`, and
   `render(self, palette: Palette) -> str`.
2. Start the file with `header_comment(palette)` (or include the no-network sentence in the
   metadata for formats without comments).
3. Register the instance in `export/__init__.py` and add the name to `EXPORT_TARGETS` in
   `config.py`.
4. Add a structural test in `tests/test_exporters.py` and usage notes in `docs/THEMES.md`.

## Invariants enforced by tests

| Invariant | Test |
|---|---|
| No networking imports or URL literals in `src/` | `test_no_network.py` |
| No key-event references in `src/` | `test_no_keyboard.py` |
| Only allowed tables, categories, geometry keys; no sentinels stored | `test_privacy.py` |
| Same inputs -> identical PNG bytes | `test_render_determinism.py` |
| Tile std <= budget x 1.15 after the guard | `test_guard.py`, `test_render_invariants.py` |
| Band luminance change 1-8%; grain variance down >= 30% | `test_render_invariants.py` |
| Moss coverage within +/-3% of target; zero below 0.08 | `test_moss.py` |
| All SQL in `store/repo.py` | code review; enforced by convention |
