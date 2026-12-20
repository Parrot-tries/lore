# Roadmap

Everything below is unbuilt. Items marked P2 were in the original scope but cut or left
partial for the release candidate; the rest are ideas.

## P2 items from the original plan

- **Autostart CLI.** `lore autostart enable|disable|status` is implemented and unit-tested
  with a temporary `LORE_HOME` (Linux/macOS). The writers still need a real run on each
  platform, and the Windows Run key path is untested in CI.
- **Multi-monitor rendering.** `Repository` methods accept a `monitor` index and the schema
  stores it, but the collector, wear model and renderer use monitor 0 only.
- **Light/dark mode by time of day.** `render.mode` is fixed in config.
- **Real-platform verification.** `tools/platform_smoke.py` plus the `platform-smoke` CI job
  run the collectors, wallpaper setters and exporters on Linux X11, Linux Wayland and macOS.
  Cells in `docs/PLATFORMS.md` stay `untested` until a run is recorded.

## Bigger ideas

- **Seasons.** A slow annual palette and lighting drift tied to the local date. No weather
  APIs; Lore has no network code.
- **Heirloom export.** `lore heirloom` bundles a year of aging into a printable poster PNG.
- **Multi-monitor continuity.** One crack crossing two monitors; paths wearing across the
  bezel.
- **History scrubber.** A static HTML export with a slider through stored days (stdlib
  `http.server` is banned by the no-network rule; a self-contained file is fine).
- **Plugin stress sources.** An entry-point group `lore.stress` for local sensors such as
  failing local tests or a mail queue, still local-only by contract.
- **Widget snippets.** conky, Rainmeter and Ubersicht examples that read `lore-palette.json`.
- **Accessibility mode.** Reduce effect strength to 0.3 and guarantee contrast >= 10:1 in
  icon zones.
- **Wear heatmap from a real session.** A one-day manual trial to tune half-lives against
  real usage rather than the simulator.
