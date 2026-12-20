# Roadmap

Everything below is unbuilt. Items marked P2 were in the original scope but cut or left
partial for the release candidate; the rest are ideas.

## P2 items from the original plan

- **Autostart CLI.** `desktop/autostart.py` contains the systemd unit, launchd plist and
  Windows Run key writers, but no `lore autostart enable|disable|status` command exists yet,
  and the module was never executed.
- **Multi-monitor rendering.** `Repository` methods accept a `monitor` index and the schema
  stores it, but the collector, wear model and renderer use monitor 0 only.
- **Light/dark mode by time of day.** `render.mode` is fixed in config.
- **Real-platform verification.** Run the collectors, wallpaper setters and exporters on
  Linux X11, Linux Wayland and macOS, then update `docs/PLATFORMS.md`.
- **1080p performance.** The 4.0 s render budget is missed (5.9-6.4 s on the build machine).
  Profiling points at the per-segment Python loop in gold rendering and repeated grid
  unpacking in wear computation.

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
