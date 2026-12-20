# Themes

`lore export --target all --out DIR` writes nine theme files from the current signature
palette. Every file starts with (or carries in metadata) the sentence "Generated locally.
Lore has no network access." Writes are atomic, and no exporter can write outside `DIR`.

**Tested vs structural:** all nine files are checked in `tests/test_exporters.py` for
structure, hex format (`#rrggbb`, lowercase), the 16 ANSI colours and the fg/bg values. JSON
and TOML are additionally parsed with `json` and `tomllib`. None of the nine was loaded into
its target application on this build; treat the "load it" steps below as untested
instructions that follow each app's documented format.

## Colour guarantees

Contrast ratios use WCAG relative luminance against the palette `bg`:

| Pair | Minimum |
|---|---|
| `fg` vs `bg` | 7.0 |
| `fg_muted` vs `bg` | 4.5 |
| `accent`, `accent2`, `accent3` vs `bg` | 3.0 |
| each ANSI colour vs `bg` | 4.5 |

`ensure_contrast` nudges OKLCH lightness in 0.005 steps until the ratio holds.

**Documented exemptions** (16-colour ANSI set only):

- dark mode: `black` and `bright_black` are exempt, so they stay dark enough to be black;
- light mode: `white` is exempt, so it stays light.

`danger`, `warn`, `ok` and `info` are fixed semantic colours and are not part of the
guarantee table; they are contrast-checked only indirectly through `accent`-family tests.

Guarantees are asserted for 200 random hues in both modes.

## How to use each file

- **json** - `lore-palette.json`: all fields, `ansi[16]`, `meta{version, as_of, hue, mode}`.
  Read it from your own scripts or widget.
- **css** - `lore.css`: `:root { --lore-bg: ...; --lore-ansi-0: ...; }`. Include it from a
  browser start page: `<link rel="stylesheet" href="lore.css">` (or copy the variables into
  `:root`). The header notes that it is neutral to `prefers-color-scheme`; import the mode
  you exported.
- **vscode** - `lore.vscode-settings.json`: paste its two keys (`workbench.colorCustomizations`,
  `editor.tokenColorCustomizations`) into your `settings.json`, or merge with your editor.
- **terminal** - `lore.ansi.txt`: `cat` it in a truecolor terminal to see 16 swatches; the
  last 16 lines are the hex list. `lore status` uses the same preview.
- **alacritty** - `lore.alacritty.toml`: append the `[colors.*]` tables to
  `~/.config/alacritty/alacritty.toml`. Needs Alacritty 0.13+ for TOML syntax.
- **kitty** - `lore.kitty.conf`: `include lore.kitty.conf` from `kitty.conf`.
- **gtk** - `lore.gtk.css`: copy to `~/.config/gtk-4.0/gtk.css` for GTK 4 / libadwaita
  applications that read `@define-color` entries.
- **windows-terminal** - `lore.wt.json`: the `scheme` object goes into the `schemes` array of
  `settings.json`, then set `"colorScheme": "Lore"` in a profile. Field names follow the
  Windows Terminal scheme schema (`black`, `red`, ..., `purple`, ..., `brightWhite`).
- **xresources** - `lore.Xresources`: `#include "lore.Xresources"` in `~/.Xresources`, then
  `xrdb -merge ~/.Xresources`.

## Signature hue

Categories map to anchor hues: code 265, terminal 195, browser 235, comms 330, media 15,
design 305, office 85, games 25, system 150, other 60. Seconds from the last 14 days are
weighted by `0.5^(age / 7)` and combined as a circular mean. Under 600 weighted seconds the
default hue is 250. The stored hue moves at most 6 degrees per day-equivalent, so exports
never jump.
