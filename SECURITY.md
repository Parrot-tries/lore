# Security Policy

## Reporting a vulnerability

Open a private security advisory on the repository, or contact a maintainer directly. Do not
open a public issue for a vulnerability. Include the version, your platform, the steps to
reproduce and what you observed. Expect an initial reply within a few days.

## What Lore does and does not do

- **No network code.** Ten networking modules (`socket`, `ssl`, `http`, `urllib`, `requests`,
  `httpx`, `aiohttp`, `ftplib`, `smtplib`, `xmlrpc`, `webbrowser`, `telnetlib`) are banned in
  `src/` by `tests/test_no_network.py`, which runs in CI. There is no telemetry, no update
  check and no remote logging.
- **No key-event hooks.** `tests/test_no_keyboard.py` fails if key-event APIs are referenced
  in `src/`. The pointer listener uses `pynput.mouse` only.
- **Local data only.** Everything is stored in one SQLite file under the data directory.
  The file is readable by your user account and is not encrypted at rest.

## Custom stress commands

`stress.custom` entries in `lore.toml` run commands **you** wrote. They are executed with
`shell=False`, a 5-second timeout and a 4 KB output cap, and the output is parsed as a single
number. Lore never adds a command or fetches one from anywhere. A malicious `lore.toml`
from someone else is as dangerous as any script you choose to run; treat config files from
untrusted sources the same way.

## Stress sources and subprocesses

Lore starts local tools with `shell=False` and short timeouts: `git status --porcelain` for
configured repositories, `osascript` on macOS, `xdotool`/`xprop` on X11, and the wallpaper
setters (`gsettings`, `plasma-apply-wallpaperimage`, `xfconf-query`, `swaymsg`, `feh`). The
macOS wallpaper path rejects paths that contain quotes or newlines.

## Exported files

Exports are written atomically inside the export directory; exporters refuse to write
outside it. The `lore.Xresources` file uses the standard `#include`-able format, and
`lore.vscode-settings.json` is a JSON snippet you merge yourself; neither is applied
automatically.

## Supported versions

Only the latest release candidate (`0.1.0-rc1`) receives fixes.
