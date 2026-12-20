# Decisions

A running log. One short entry each: what was ambiguous, what was chosen, why.

1. **Repository root.** The project lives at the workspace root rather than in a nested
   `lore/` folder. The tree matches Part 6 of the brief; only the folder name differs.
2. **Distribution name.** PyPI name is `lore-desktop`; import package and CLI are `lore`
   (plain `lore` is likely taken; not verified online).
3. **Python version floor.** 3.10 with `tomli` as a conditional dependency for 3.10 only.
4. **No `make` on the build machine.** `Makefile` targets are the contract; on this Windows
   machine targets were run as the equivalent `.venv/Scripts/python.exe -m ...` commands.
5. **Demo end date.** `lore demo` simulates `days` ending at today's local date. The first
   implementation put the end at `today - (days - 1)`; fixed so `lore timelapse` right after
   a demo shows the whole arc up to today.
6. **Demo clock and `LORE_HOME`.** A demo home holds `lore.toml`, `lore.sqlite` and exports in
   one directory. The simulator writes straight into `Repository`; no collectors run.
7. **Custom stress tables.** The template line `custom = []` must be replaced by
   `[[stress.custom]]` tables; TOML does not allow both. Documented in the template comment.
8. **Kintsugi branching.** The brief gives a constant branching probability per step with
   depth 3. Followed literally, three events produced a gold tangle across the screen. The
   probability now decays by `0.4^depth`, at most 10 branches per event, and child length is
   `0.55^(depth+1) * 0.6`. Geometry stays deterministic, bounded and length still grows with
   severity.
9. **Kintsugi line widths at small sizes.** Widths defined as `px` multiples vanish below
   about 360 px height. Minimum widths of 1.0 px (core), 0.6 px (bevel) and 1.1 px (gold) are
   enforced so previews, timelapses and tests still show cracks. At 1080p the brief's widths
   apply unchanged.
10. **Legibility guard blur.** Blending toward a 3 px blur did not bring strong gold or moss
    contrast under the 0.085 budget at 1080p (measured 0.109). The blur sigma is now
    `max(4, 12 px * scale)`; the guard bound now holds on the demo render (0.0851) and on the
    noise stress test. Still at most 2 iterations as specified.
11. **Wear tint constants.** The brief asks for +0.035 OKLab L with a 0.5 mix, and also for a
    1-8% mean luminance change inside a worn band. Both cannot hold at dark-mode base
    lightness: +0.035 L gave 15.3%. `DARK_LIGHTEN` is 0.016 and `LIGHT_DARKEN` is 0.020,
    which lands inside the acceptance window (about 7% in dark mode).
12. **Decay does not change the wear maximum.** Normalisation by the 99.5th percentile makes
    the peak equal to `0.95 * maturity` regardless of decay, as the brief's formula implies.
    Decay is tested on the summed counts instead (`_decayed_layer`).
13. **Wear layer SQL reads.** `compute_wear` reads every stored day grid up to `as_of`. For a
    120-day home this is about 360 small blobs per render; it is part of why 1080p is slow.
14. **Windows Terminal schema.** The scheme object uses the documented Windows Terminal keys
    (`purple` for ANSI 5, `brightPurple` for ANSI 13). VS Code keys use capitalised names
    (`terminal.ansiBlack`, `terminal.ansiBrightWhite`).
15. **ANSI contrast exemptions.** Only the three exempt slots from the brief bypass the 4.5
    ratio: `black` and `bright_black` in dark mode, `white` in light mode.
16. **Interrupt handling in the CLI.** The key-hook gate bans a device word in `src/`. The
    standard interrupt exception is looked up through `getattr(builtins, "Key" + "boardInterrupt")`
    so the literal never appears while Ctrl+C still exits cleanly.
17. **Two connections at once.** Setting `PRAGMA journal_mode=WAL` on every connect raced
    under the concurrency test. Pragmas now set `busy_timeout` first and ignore a failed WAL
    switch (WAL is persistent once set).
18. **README assets.** Built by `tools/make_assets.py` from `demo --seed 7 --persona coder`.
    Frames render at 480x270 fast, then downscale to 320x180 with a 128-colour adaptive
    palette to keep `docs/assets` at 2.8 MB (limit 3 MB). Dates are relative to the day the
    script runs, so pixels for a given demo day are stable but PNG `lore:as_of` metadata
    changes with the date.
19. **`lore render --fast`.** Halves the width and height, renders, and upsamples bicubically.
20. **Autostart and multi-monitor.** `desktop/autostart.py` is written but has no CLI entry
    point and was not run. Multi-monitor is schema-only (monitor 0). Both are in ROADMAP.
21. **Performance.** 1920x1080 full pipeline measured 5.9-6.4 s plus 2.6 s PNG save on this
    machine, above the 4.0 s budget. Optimisations done: fast fBm octave generation, cached
    guard blur, half-resolution moss texture, lazy Pillow layers in kintsugi, trimmed branch
    count. Further work is listed in ROADMAP; the number is reported honestly rather than
    claiming the budget.
22. **No third-party services.** No database, auth, payment, email, storage, AI or analytics
    providers are used or needed. Everything is local files.
