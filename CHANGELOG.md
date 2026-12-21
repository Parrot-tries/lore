# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-20

First release candidate.

### Added

- **Wear model**: half-life decayed traffic, dwell and click grids on a 256x144 lattice,
  maturity from active hours, percentile normalisation.
- **Render pipeline**: `slate`, `paper`, `concrete` and `oak` procedural surfaces with
  heightmap lighting; desire paths with erosion, tint and edge halo; coffee rings; click
  pits; dust; calibrated moss; kintsugi cracks that fill with gold over `heal_days`;
  vignette; triangular dithering; legibility guard and safe zones.
- **Colour**: OKLab/OKLCH conversions with gamut clamp, WCAG contrast with `ensure_contrast`,
  16-colour ANSI palettes, signature hue from app categories smoothed at most 6 degrees/day.
- **Exporters**: JSON, CSS, VS Code settings, terminal ANSI swatches, Alacritty TOML,
  Kitty, GTK CSS, Windows Terminal scheme, Xresources.
- **Storage**: one SQLite file with WAL, migrations via `PRAGMA user_version`, all SQL in
  `store/repo.py`.
- **Collectors**: pointer listener (`pynput.mouse` only, coalesced at 20 Hz), active-app
  category seconds (process name discarded), health signals (uptime, Downloads and Desktop
  counts, Trash size where supported, disk fraction).
- **Stress sources**: disk pressure, optional git dirtiness, user-authored commands with
  `shell=False`, 5 s timeout and 4 KB output cap; hysteresis state machine with server
  confirmations and gold healing.
- **Daemon**: `lore run` with `tick()` and `run_forever()`, pause/resume, per-step error
  isolation, graceful flush on shutdown.
- **Desktop**: wallpaper setters for Windows, macOS and Linux desktop environments, display
  size detection, timestamped wallpaper files with pruning. Autostart module and the
  `lore autostart enable|disable|status` CLI command.
- **CLI**: `init`, `run`, `render`, `apply`, `status`, `export`, `timelapse`, `demo`, `wipe`,
  `tidy`, `pause`, `resume`, `privacy`, `purge`, `doctor`, `autostart`.
- **Demo and timelapse**: `coder`, `designer` and `gamer` personas; 120-day demo in about
  4.6 s; looping GIF with day labels and size fallback.
- **Docs and CI**: README with generated assets, architecture, privacy, rendering, themes,
  platforms, roadmap and decisions docs; a static landing page in `docs/index.html` with a
  social share image; GitHub Actions for lint, types, tests on a 3-OS x 3-Python matrix, a
  separate `privacy-gates` job, wheel build, a `platform-smoke` job and a tag-triggered
  release.

### Changed

- **Faster 1080p render.** Multi-level Gaussian blur, coarse-grid fBm/ridged noise, shared
  shading maps, vectorised guard tile statistics, in-place blending, cached moss colour
  ramp, and 2x kintsugi supersampling above 720p with integer box reduction for the gold
  layer. 1920x1080 `render_wallpaper` now measures 3.4-3.7 s (median 3.47 s) instead of
  5.9-6.4 s, so the 4.0 s render budget is met. Generated assets were rebuilt with the new
  pipeline.

### Known limitations

- `save_png` with `optimize=True` adds about 3.0 s on the build machine; it is reported
  separately from the 4.0 s render budget.
- Verified on Windows only. Linux, macOS, Wayland, autostart and multi-monitor paths are
  untested or unsupported; see `docs/PLATFORMS.md`.
- Exporters are tested structurally; none was loaded into its target application.

[0.1.0]: https://github.com/lore-desktop/lore/releases/tag/v0.1.0-rc1
