<div align="center">

<img src="docs/assets/favicon.svg" width="72" height="72" alt="lore logo">

# lore

**Your desktop has lore.** It ages with how you actually use it.

[![CI](https://github.com/Parrot-tries/lore/actions/workflows/ci.yml/badge.svg)](https://github.com/Parrot-tries/lore/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python: 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![no network](https://img.shields.io/badge/network-none-brightgreen.svg)](docs/PRIVACY.md)

[**Website**](https://parrot-tries.github.io/lore/) · [**Portfolio**](https://parrot-tries.github.io/#project-lore) · [Try the demo](#try-it-in-30-seconds) · [How it works](#the-five-mechanics) · [Privacy](#privacy) · [Commands](#commands) · [Contents](#contents)

</div>

![Lore timelapse: 120 days of use on a coder desktop](docs/assets/hero.gif)

*`lore timelapse` from `lore demo --seed 7 --persona coder`: 120 simulated days, one frame per sampled day.*

## Contents

- [What is lore?](#what-is-lore) · [Why it is different](#why-it-is-different) · [Try it in 30 seconds](#try-it-in-30-seconds) · [The five mechanics](#the-five-mechanics) · [Privacy](#privacy) · [Commands](#commands) · [Clean up and uninstall](#clean-up-and-uninstall)
- [Config highlights](#config-highlights) · [Exports](#exports) · [Architecture](#architecture-summary) · [Platform support](#platform-support) · [FAQ](#faq) · [For reviewers and hiring managers](#for-reviewers-and-hiring-managers) · [Contributing](#contributing)

## What is lore?

Your keyboard collects shine. Your desk collects rings. Your wallpaper stays factory-new forever.

**lore** is a local wallpaper engine that treats your screen like a well-used object:

- Routes you move your pointer through every day get polished into **desire paths**.
- Places where the pointer rests leave faint **coffee rings**.
- Corners you never touch gather **dust**, and neglected systems grow **moss** inward from the edges.
- Stressful periods — a full disk, a dirty repo, a command you chose — open **kintsugi cracks** that heal into gold once the problem is gone.
- Your apps pick a **signature colour** that carries into your terminal, editor and desktop theme.

It reads coarse counts only: a 256×144 pointer grid, seconds per app *category* (never window titles), and machine hygiene numbers. It has **no network code at all**, and CI fails the build if anyone adds a network module or a key hook.

| Day 0 | Day 30 | Day 120 |
|---|---|---|
| ![day 0](docs/assets/day0.png) | ![day 30](docs/assets/day30.png) | ![day 120](docs/assets/day120.png) |

## Why it is different

- **Local only by construction.** No server, no account, no telemetry. Two AST tests ban networking modules, URL literals and key hooks in `src/`; both run as a separate CI job.
- **Deterministic rendering.** The same data, seed and date produce byte-identical PNGs.
- **Real algorithms, no ML black boxes.** Gradient noise and fBm, OKLab/OKLCH colour with WCAG contrast, Bresenham stamping on a 256×144 grid, exponential half-life decay, and a hysteresis state machine for cracks.
- **Readable by design.** A legibility guard keeps every effect inside a contrast budget, and safe zones fade effects behind desktop icons.
- **Honest about platforms.** Built and tested on Windows. Linux and macOS paths run in a 3-OS × 3-Python CI matrix plus a platform smoke test; the exact feature table is in [docs/PLATFORMS.md](docs/PLATFORMS.md).
- **Ships like a product.** A clean CLI, an installable wheel, a release workflow, GitHub Pages, themed exports, a changelog, issue forms and a security policy.

## Try it in 30 seconds

Requirements: Python 3.10+ (and `pip`). A PyPI release of `lore-desktop` is planned; until it is out, install from source:

```sh
git clone https://github.com/Parrot-tries/lore.git
cd lore
pip install -e .                        # add ".[collect]" for live mouse and app categories

lore demo --days 120 --out ./demo-data  # fake 120-day history in an isolated folder
LORE_HOME=./demo-data lore render --out aged.png   # macOS, Linux, Git Bash

# PowerShell
$env:LORE_HOME = "./demo-data"; lore render --out aged.png
```

Then open `aged.png`. To age your real desktop (opt-in, after a privacy summary):

```sh
lore init   # prints exactly what is collected and asks for consent
lore run    # foreground daemon, renders every 60 minutes; Ctrl+C stops it
lore status # maturity, neglect, dust, cracks, signature hue and palette
```

These commands were run on this build on Windows with Python 3.12. The test suite also runs on Python 3.10 and 3.13 and on Linux and macOS in CI. `lore demo` never touches your real database.

## The five mechanics

1. **Desire paths** — Mouse routes that repeat become smoother and slightly worn, with a faint edge halo. The grain variance inside a worn band drops by about 70%. (`render/wear_layer.py`)
2. **Coffee rings** — Pointer dwell hotspots leave up to seven faint ring stains whose radius grows with dwell time. (`render/rings.py`)
3. **Dust and moss** — Dust settles in untouched regions. The neglect index feeds a calibrated moss coverage target, capped at `max_moss_coverage` (35% by default). (`render/dust.py`, `render/moss.py`, `model/neglect.py`)
4. **Kintsugi** — Stress events open a jagged crack (dark core, light bevel, soft shadow). When the stress clears, gold fills the crack over `heal_days` and stays as a scar.

   ![A healed crack at 2x](docs/assets/kintsugi.png)

5. **Signature colour** — A palette is derived from app categories in OKLCH with guaranteed contrast, nudged at most 6 degrees per day, and exported to your terminal, editor, browser CSS and more.

   ![Palette swatches](docs/assets/palette.png)

## Privacy

- **Opt-in.** `lore init` prints what is collected and requires a `y` answer or `--yes`.
- **No network code.** Ten networking modules are banned in `src/` by an AST test; no URL literal is allowed in code.
- **No key hooks.** Key-event APIs and the words around them are banned in `src/` by a second test.
- **Coarse data only.** Pointer data is counts on a 256×144 grid per day. App usage is seconds per category per day; process names are discarded in memory. Window titles, file names, URLs, clipboard and screenshots are never touched.
- **Inspect and delete.** `lore privacy` prints the database path, size, row counts, date range, categories and an ASCII heatmap. `lore purge --yes` deletes the database.
- Both gates run in CI in a separate `privacy-gates` job. Full details and the threat model: [docs/PRIVACY.md](docs/PRIVACY.md).

Privacy is the reason there is no account and no cloud sync. Your data exists in one local SQLite file.

## Commands

| Command | What it does |
|---|---|
| `lore init [--yes]` | Privacy summary, consent, config and database. Idempotent. |
| `lore run [--once]` | Collection and render daemon. `--once` runs one cycle and exits. |
| `lore render [--out PATH] [--size WxH] [--style S] [--mode M] [--as-of DATE] [--fast] [--seed N] [--demo-state]` | Render from the database without applying it. |
| `lore apply` | Render and set the desktop wallpaper. |
| `lore status [--json]` | Maturity, neglect, dust, cracks, signature hue and swatches. |
| `lore export [--target T ...] [--out DIR]` | Export themes (`json`, `css`, `vscode`, `terminal`, `alacritty`, `kitty`, `gtk`, `windows-terminal`, `xresources`, or `all`). |
| `lore timelapse [--days N] [--fps F] [--size WxH] [--out FILE]` | Render the aging process as a looping GIF. |
| `lore demo [--days N] [--seed S] [--persona P] [--out DIR]` | Simulated home with `coder`, `designer` or `gamer` data. Never touches the real database. |
| `lore wipe` / `lore tidy` | Record a cleaning ritual: dust resets, moss recedes over days. |
| `lore pause` / `lore resume` | Stop or restart collection and rendering. |
| `lore autostart enable\|disable\|status` | Install, remove or inspect desktop autostart for the daemon. |
| `lore privacy` / `lore purge [--yes]` | Show everything stored, or delete it. |
| `lore doctor` | Report per-feature availability with one-line fixes. |

Global flags: `--version`, `-v/--verbose`, `--home PATH`. Exit codes: `0` ok, `2` user error, `1` internal failure.

## Clean up and uninstall

- `lore pause` stops collection and rendering; `lore resume` restarts both.
- `lore autostart disable` removes the daemon entry from desktop autostart (`lore autostart status` confirms).
- `lore wipe` records a cleaning ritual (dust resets, moss recedes over days); `lore purge --yes` deletes the database and the next render is pristine.
- `pip uninstall lore-desktop` removes the package.
- To remove everything, also delete the data directory; `lore privacy` prints its path and `--home PATH` or `LORE_HOME` selects a different one.

## Config highlights

`lore init` writes `lore.toml` with comments for every key. Five that matter most:

| Key | Default | Effect |
|---|---|---|
| `render.style` | `slate` | `slate`, `paper`, `concrete` or `oak`. |
| `render.mode` | `dark` | `dark` or `light`, with contrast guaranteed in both. |
| `effects.strength` | `0.8` | Global multiplier for all wear effects, `0`..`1`. |
| `effects.safe_zones` | `[[0.02, 0.04, 0.22, 0.60]]` | Rectangles where effects fade to 25% to protect icons. |
| `effects.legibility_budget` | `0.085` | Maximum local luminance standard deviation (64 px tiles). |

Full template with all sections: [src/lore/config.py](src/lore/config.py) (`DEFAULT_TOML`).

## Exports

| Target | File | Notes |
|---|---|---|
| `json` | `lore-palette.json` | Every field, 16 ANSI colours, metadata. |
| `css` | `lore.css` | `:root` custom properties. |
| `vscode` | `lore.vscode-settings.json` | Merge into `settings.json`. |
| `terminal` | `lore.ansi.txt` | Truecolor ANSI swatches plus hex list. |
| `alacritty` | `lore.alacritty.toml` | TOML colour table. |
| `kitty` | `lore.kitty.conf` | `color0..color15`, cursor, selection. |
| `gtk` | `lore.gtk.css` | `@define-color` entries. |
| `windows-terminal` | `lore.wt.json` | Scheme object named `Lore`. |
| `xresources` | `lore.Xresources` | `*.foreground`, `*.background`, `*.color0..15`. |

All nine files parse in tests; none was tried inside the real application, except that JSON and TOML are parsed with standard libraries. How to include each one: [docs/THEMES.md](docs/THEMES.md).

## Architecture summary

Lore is a one-way pipeline: collectors write small batches to SQLite, pure models turn counts into state, a pure renderer turns state into pixels, and exporters write local files. No module in `model/`, `render/`, `color/` or `export/` imports SQLite, a clock or an OS API. Full detail and extension recipes: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Layer | Modules | Job |
| --- | --- | --- |
| Collect | `collect/` | Coarse pointer grids, app-category seconds, health and stress readings from the OS; process names are discarded in memory. |
| Store | `store/schema.py`, `store/repo.py` | The only SQL in the project: schema, migrations via `PRAGMA user_version`, and repositories. |
| Model | `model/` | Half-life wear decay, category mapping, neglect index and the stress hysteresis state machine. Pure functions of stored counts. |
| Render | `render/`, `color/` | Surface, lighting, wear, rings, pits, dust, moss, kintsugi, safe-zone guard and dither; OKLab to OKLCH palette with WCAG contrast. Pure functions of a `RenderRequest`. |
| Export | `export/`, `desktop/` | Nine theme exporters (JSON, CSS, VS Code, terminal formats), timelapse GIFs and per-platform wallpaper setters. |
| Entry | `cli.py`, `collect/scheduler.py` | Argparse CLI and the daemon loop that drains collectors, runs stress checks, renders and applies. |

Determinism contract: every random draw comes from `derive(seed, *labels)` (blake2b feeding PCG64); a render depends only on its `RenderRequest`, `WearState`, `Palette` and stress events; `FakeClock` and `LORE_HOME` make demos and tests reproducible; PNG metadata is limited to `lore:version`, `lore:seed`, `lore:as_of`. Tests assert byte-identical output, seed sensitivity, healing over time and metadata hygiene.

Invariants enforced by the test suite: no networking imports or URL literals and no key-event references in `src/` (two separate privacy-gate tests), only allowed tables, categories and keys stored, tile luminance within the legibility budget, band luminance change between 1% and 8% with grain variance down at least 30%, and moss coverage within 3% of its target and zero below 0.08.

## Platform support

Built and tested on Windows (win32, CPython 3.12). Linux and macOS code paths exist and run in CI (tests on Ubuntu, Windows and macOS; platform smoke jobs on Linux X11, Linux Wayland and macOS). The honest feature-by-platform matrix is in [docs/PLATFORMS.md](docs/PLATFORMS.md).

## FAQ

**Will it slow my computer?** Rendering happens every 60 minutes by default. An empty database renders a pristine 1920×1080 wallpaper in 1.0 s; a full demo state takes 3.4–3.7 s (median 3.5 s) plus 3.0 s to save on the build machine. Collection is a coalesced mouse listener and a 5-second poll.

**Does it record keystrokes?** No. There is no key-event API anywhere in `src/`, and a test fails the build if one is added.

**Can I reset?** `lore wipe` clears dust, `lore tidy` starts moss receding, `lore purge --yes` deletes the database and the next render is pristine.

**Why moss?** Neglect should be visible without being loud. Moss grows from the edges inward, never in the centre, and recedes over days after a tidy, like the real thing.

**Measured numbers (this build):** 254 tests, 88% coverage, demo of 120 days in 4.6 s, hero GIF 90 frames / 1.6 MB, `docs/assets` about 3.0 MB total, 1080p `render_wallpaper` 3.4–3.7 s, median 3.47 s over 5 runs (within the 4.0 s budget; method and limits in [docs/RENDERING.md](docs/RENDERING.md)).

## For reviewers and hiring managers

<details>
<summary><strong>What this repo demonstrates</strong></summary>

- **Privacy by construction:** CI fails the build if any network or key-hook code is added. See [tests/test_no_network.py](tests/test_no_network.py), [tests/test_no_keyboard.py](tests/test_no_keyboard.py), and the `privacy-gates` job in [.github/workflows/ci.yml](.github/workflows/ci.yml).
- **Deterministic rendering:** the same data, seed and date produce byte-identical PNG files. See [tests/test_render_determinism.py](tests/test_render_determinism.py).
- **Clean architecture:** `model/` and `render/` are pure functions of their inputs, all SQL lives in [src/lore/store/repo.py](src/lore/store/repo.py), and OS calls live in `collect/` and `desktop/`. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Real algorithms, no ML black boxes:** gradient noise and fBm, OKLab/OKLCH colour with WCAG contrast, Bresenham stamping on a 256×144 grid, exponential half-life decay, and a hysteresis state machine for cracks.
- **Testing discipline:** 254 tests, 88% line coverage, and a 3-OS × 3-Python CI matrix. Measured locally: see [Measured numbers](#faq).
- **Graceful degradation:** on Wayland or a headless machine, missing collectors report `missing` in `lore doctor` and the daemon keeps rendering. See [docs/PLATFORMS.md](docs/PLATFORMS.md).
- **Product thinking:** a legibility guard keeps every effect inside a contrast budget, and safe zones fade effects behind desktop icons.
- **Ships like a product:** an installable wheel, a release workflow, a landing page, a changelog, issue forms and a security policy.

</details>

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the privacy contract, and recipes for adding a surface, an effect or an exporter. By participating you agree to [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Security notes: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md). Design notes and trade-offs: [docs/DECISIONS.md](docs/DECISIONS.md).

MIT, copyright (c) 2026 Lore contributors.

Wabi-sabi, in one sentence: nothing lasts, nothing is finished, and nothing is perfect, so the wallpaper might as well show it.
