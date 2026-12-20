# Privacy

Lore collects the minimum it needs to age a wallpaper, stores it in one local SQLite file,
never sends it anywhere, and lets you read and delete all of it with two commands.

## What is stored

| Table | Field | Why |
|---|---|---|
| `meta` | `install_id` | Stable seed for procedural noise. A random integer, not a machine id. |
| `meta` | `palette_hue`, `palette_hue_ts` | Smoothed signature colour so exports do not lurch. |
| `meta` | `paused` | `lore pause` / `lore resume` state. |
| `day_grids` | `day`, `layer`, `w`, `h`, `data` | One 256x144 zlib-compressed uint32 grid per day for `traffic`, `dwell`, `clicks`. Counts only. |
| `day_apps` | `day`, `category`, `seconds` | Seconds per app category per day. One of ten categories. |
| `day_activity` | `day`, `active_seconds` | Total active seconds for maturity. |
| `neglect_samples` | `ts`, six signal columns, `index_value` | Smoothed neglect history for timelapses. |
| `stress_events` | `key`, `kind`, `severity`, `opened_at`, `healed_at`, `seed`, `geometry` | Crack record. `key` is `disk`, `cmd:<name>`, or `git:<12 hex of a hash of the path>`. `geometry` is normalised crack polylines. |
| `rituals` | `ts`, `kind` | `wipe` and `tidy` timestamps. |

## What is never stored or requested

- Window titles, file names, URLs, clipboard content, screenshots, screen contents.
- Process names or command lines (a process name is mapped to a category in memory, then
  discarded).
- Usernames, hostnames, IP or MAC addresses, keystrokes.
- Raw pointer coordinates. Only counts per cell of the 256x144 grid reach disk.
- PNG metadata carries only `lore:version`, `lore:seed` and `lore:as_of`. No paths.

The health collector counts entries in `~/Downloads` and `~/Desktop` and sums sizes in the
Trash folder; it never keeps a name. Trash size is reported as 0 on Windows (not implemented).

## How the rules are enforced

| Rule | Enforcement |
|---|---|
| R1 no network code | `tests/test_no_network.py` AST-scans every `src/lore/**/*.py` for ten banned modules and for `http://`/`https://` string literals. Run in the `privacy-gates` CI job. |
| R2 no key hooks | `tests/test_no_keyboard.py` fails on key-event API names and the word for the device in `src/`. |
| R3/R4/R5 no raw data | `tests/test_privacy.py` runs the demo, dumps the database and checks tables, categories and geometry keys. The window collector test feeds `SECRET-PROC-424242.exe` and checks nothing survives. `tests/test_collectors_fake.py` checks the same for the window collector. |
| R6 inspect and delete | `lore privacy` prints row counts, date range, categories and an 80x22 ASCII heatmap of all traffic; `lore purge --yes` deletes the database file. Tested in `tests/test_cli.py`. |
| R7 opt-in | `lore init` requires `y` or `--yes`; a missing config means consent is `false` and the daemon refuses to run. Tested in `tests/test_cli.py`. |
| R8 custom stress commands | Only commands written by the user in `lore.toml`; run with `shell=False`, 5 s timeout, 4 KB output cap, parsed as one number. |

Custom stress commands run arbitrary programs that *you* put in your own config. That is the
same trust level as your shell start-up files. Lore never adds a command on its own.

## Inspect and delete

```sh
lore privacy          # path, size, row counts, date range, categories, heatmap
lore purge --yes      # delete the database; the next render is pristine
```

`lore purge` removes `lore.sqlite` and its `-wal`/`-shm` companions. The config file and
exported PNG/theme files stay; delete them yourself if you want.

## Threat model

Be plain about it: someone who can read `lore.sqlite` learns:

- a coarse 256x144 heatmap of where the pointer moves, rests and clicks, per day;
- which *categories* of app were used, and for how long, per day;
- machine hygiene numbers over time (uptime, clutter counts, Trash size, disk fraction);
- how often you cleaned up and when cracks opened and healed.

That is enough to infer habits: working hours, focus periods, long absences, rough days.
It is not enough to recover text you typed, pages you visited, files you touched, or exact
window contents. The file is not encrypted at rest: anyone with access to your user account
can read it, so use full-disk encryption if that matters to you.

Lore has no telemetry and no update check. The only outbound side effects of any kind are
the local subprocesses that the collectors and wallpaper setters start (`osascript`,
`xdotool`, `xprop`, `git status`, `gsettings`, ...), and user-authored stress commands.

## Data locations

Default roots come from `paths.py`; set `LORE_HOME` to put config, data and cache in one
directory (the demo does this). `lore init` prints the exact config and database paths.
