# Platforms

This build ran on **Windows (win32), CPython 3.12.10**. Nothing was executed on Linux or
macOS. Cells marked `verified` were exercised by tests or commands on this machine; cells
marked `untested` mean the code exists but was never run there; `unsupported` means it is
not implemented.

| Feature | Linux X11 | Linux Wayland | Windows | macOS |
|---|---|---|---|---|
| Render, palette, exporters, timelapse | untested | untested | verified | untested |
| CLI and demo simulator | untested | untested | verified | untested |
| Mouse collector (`pynput.mouse`) | untested | untested | untested (extra not installed here) | untested |
| Pointer display size | untested (self-calibrating) | untested (self-calibrating) | untested | untested (Quartz if present, else self-calibrating) |
| Window/app-category collector | untested (`xdotool` / `xprop` + psutil) | unsupported (reports missing) | untested (psutil missing here) | untested (`osascript`) |
| Health collector | untested | untested | partially verified (file counts and disk on temp dirs; Trash unsupported on win32) | untested |
| Disk stress source | untested | untested | verified (mocked `disk_usage` in tests) | untested |
| Git dirty stress source | untested | untested | untested (only the non-repo 0.0 path is tested) | untested |
| Custom command stress source | untested | untested | verified (runs a Python one-liner) | untested |
| Wallpaper setter | untested (gsettings, plasma, xfconf, sway, feh) | untested (same chain) | verified (`SystemParametersInfoW` reported ok by `lore doctor`) | untested (`osascript`) |
| Display size detection | untested | untested | verified (reported 1536x864) | untested |
| Autostart (`lore autostart enable|disable|status`) | untested (systemd unit written; no real run yet) | untested | untested (Run key) | untested (launchd plist) |
| Multi-monitor rendering | unsupported (one grid set, first display only) | unsupported | unsupported | unsupported |
| Light/dark auto switch by time | unsupported (choose `render.mode`) | unsupported | unsupported | unsupported |

## Platform smoke test

`tools/platform_smoke.py` runs the CLI, all nine exporters, a 320x180 render,
the wallpaper setter, every collector and the stress sources on the current
machine.  It prints one line per check with status ``ok``, ``missing``,
``skipped`` or ``error`` and exits 0 when no check raised an unexpected
error.  Run it locally with:

```sh
python tools/platform_smoke.py
```

The CI workflow (`.github/workflows/ci.yml`, job `platform-smoke`) runs the
same script on three real environments:

- Ubuntu with X11 under Xvfb (`XDG_SESSION_TYPE=x11`),
- Ubuntu with Wayland under headless Weston (`XDG_SESSION_TYPE=wayland`),
- macOS runners.

Results from those runs are not copied back into this table yet; cells remain
`untested` until a real run is recorded.  The job uploads the JSON report as
an artifact named `smoke-<label>`.

## Notes per platform

- **Windows.** Rendering, storage, palette, all exporters, the CLI, demo, timelapse and the
  wallpaper call were run. The `collect` extra (pynput, psutil) was not installed, so the
  mouse and window collectors reported `missing` in `lore doctor`. Trash size returns 0.
- **Linux X11.** The code paths exist: `xdotool`/`xprop` + psutil for active apps, a chain of
  wallpaper setters (gsettings, plasma-apply-wallpaperimage, xfconf-query, swaymsg, feh).
  None was executed. `xmllint`-style checks of exported files were not run.
- **Linux Wayland.** Active-app detection is deliberately unavailable; the mouse listener
  depends on what `pynput` supports on the session. Paper, exporters and rendering do not
  depend on the display server.
- **macOS.** `osascript` is used for the active app and the wallpaper; pointer size falls back
  to self-calibrating max-observed coordinates when Quartz is absent. None of it was run.

## How to tell what works on your machine

```sh
lore doctor
```

Each line is `ok` or `missing` with a one-line fix. Collectors that are missing are logged
once and skipped; the daemon keeps rendering.
