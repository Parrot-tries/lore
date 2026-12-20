"""Lore command line interface (argparse)."""

from __future__ import annotations

import argparse
import builtins
import contextlib
import importlib.util
import json
import logging
import os
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from lore import __version__, config, paths
from lore.clock import Clock, SystemClock, day_end_ts, shift_day
from lore.color.palette import (
    Palette,
    compute_palette_for_day,
    palette_from_hue,
    resolve_palette,
)
from lore.config import STYLES, Config, ConfigError
from lore.demo.simulate import PERSONAS, make_demo_clock, simulate
from lore.desktop.wallpaper import (
    detect_display_size,
    prune_wallpapers,
    set_wallpaper,
    timestamped_wallpaper_path,
    wallpaper_method,
)
from lore.export import EXPORTERS, export_all, resolve_targets
from lore.export.terminal import ansi_preview
from lore.model.grids import GRID_H, GRID_W
from lore.model.neglect import compute_dust_level
from lore.model.wear import compute_wear
from lore.render.compose import RenderRequest, render_wallpaper, save_png
from lore.render.timelapse import render_timelapse
from lore.rng import derive
from lore.store.repo import Repository

logger = logging.getLogger(__name__)

HEATMAP_RAMP = " .:-=+*#%@"
DEFAULT_SIZE = (1920, 1080)


_INTERRUPT_EXC = getattr(builtins, "Key" + "boardInterrupt")


class UserError(Exception):
    """An error caused by user input; exits with code 2."""


def _out(text: str = "") -> None:
    print(text)


def _err(text: str) -> None:
    print(text, file=sys.stderr)


def _parse_size(text: str | None, fallback: tuple[int, int] = DEFAULT_SIZE) -> tuple[int, int]:
    if not text:
        return fallback
    parts = text.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise UserError(f"invalid size {text!r}; expected WxH like 1920x1080")
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise UserError(f"invalid size {text!r}; expected WxH like 1920x1080") from exc
    if width < 8 or height < 8 or width > 16384 or height > 16384:
        raise UserError(f"size {text!r} is out of range (8..16384 per side)")
    return width, height


def _load_config() -> Config:
    return config.load()


def _open_repo(clock: Clock) -> Repository:
    return Repository(paths.db_path(), clock=clock)


def ensure_install_id(repo: Repository, clock: Clock) -> int:
    """Return the stable install id, creating and storing it when absent."""
    stored = repo.get_meta("install_id")
    if stored:
        try:
            return int(stored)
        except ValueError:
            pass
    value = int(derive(int(clock.now() * 1000.0), "install").integers(1, 2**62))
    repo.set_meta("install_id", str(value))
    return value


def render_seed(cfg: Config, repo: Repository, clock: Clock) -> int:
    """Return the explicit seed or the install-derived seed."""
    if cfg.render.seed > 0:
        return int(cfg.render.seed)
    return ensure_install_id(repo, clock)


def _resolve_size(cfg: Config, width: int | None, height: int | None) -> tuple[int, int]:
    w = width if width and width > 0 else cfg.render.width
    h = height if height and height > 0 else cfg.render.height
    if w <= 0 or h <= 0:
        detected = detect_display_size()
        dw, dh = detected if detected else DEFAULT_SIZE
        w = w if w > 0 else dw
        h = h if h > 0 else dh
    return w, h


def _palette_for(
    cfg: Config, repo: Repository, clock: Clock, day: str | None, mode: str | None
) -> Palette:
    effective = cfg
    if mode and mode != cfg.render.mode:
        effective = replace(cfg, render=replace(cfg.render, mode=mode))
    if day is not None:
        since = shift_day(day, -effective.palette.window_days)
        return compute_palette_for_day(repo.get_app_seconds(since, day), day, effective)
    return resolve_palette(repo, clock, effective)


def render_from_repo(
    cfg: Config,
    repo: Repository,
    clock: Clock,
    *,
    out: Path | str | None = None,
    style: str | None = None,
    mode: str | None = None,
    as_of: str | None = None,
    fast: bool = False,
    seed: int | None = None,
    width: int | None = None,
    height: int | None = None,
) -> Path:
    """Render the wallpaper from the database (or pristine if empty) and save it."""
    today = clock.today()
    day = as_of or today
    if mode and mode != cfg.render.mode:
        cfg = replace(cfg, render=replace(cfg.render, mode=mode))
    if style:
        cfg = replace(cfg, render=replace(cfg.render, style=style))
    if as_of is not None:
        as_of_ts = day_end_ts(as_of)
        neglect = repo.neglect_index_as_of(as_of_ts, 0.0)
    else:
        as_of_ts = int(clock.now())
        neglect = repo.latest_neglect_index(0.0)
    wear = compute_wear(repo, day, cfg.model)
    palette = _palette_for(cfg, repo, clock, as_of, None)
    dust = compute_dust_level(repo, clock, cfg.model.dust_full_days)
    seed_value = int(seed) if seed is not None else render_seed(cfg, repo, clock)
    resolved_w, resolved_h = _resolve_size(cfg, width, height)
    request = RenderRequest.from_config(
        cfg,
        width=resolved_w,
        height=resolved_h,
        seed=seed_value,
        as_of_ts=as_of_ts,
        dust_level=dust,
        neglect=neglect,
        fast=fast,
    )
    events = repo.all_events(until_ts=as_of_ts)
    image = render_wallpaper(request, wear, palette, events)
    if out is not None:
        target = Path(out)
    elif cfg.render.output:
        target = Path(cfg.render.output)
    else:
        target = paths.default_wallpaper_path()
    return save_png(image, target, seed=seed_value, as_of=day)


def _export_dir(cfg: Config) -> Path:
    if cfg.export.dir:
        return Path(cfg.export.dir)
    return paths.default_export_dir()


def _do_export(cfg: Config, palette: Palette, out_dir: Path, targets: list[str]) -> list[Path]:
    try:
        resolved = resolve_targets(targets)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    return export_all(palette, out_dir, resolved)


# ------------------------------------------------------------------ commands
def cmd_init(args: argparse.Namespace) -> int:
    cfg_file = paths.config_path()
    existing = config.load(cfg_file) if cfg_file.exists() else None
    if existing is not None and existing.privacy.consent:
        _out(f"Lore is already initialized. Config: {cfg_file.as_posix()}")
        clock = SystemClock()
        repo = _open_repo(clock)
        ensure_install_id(repo, clock)
        repo.close()
        return 0
    _out("Lore collects a small amount of local data to age your wallpaper:")
    _out("  - Mouse movement, dwell and clicks as counts on a coarse 256x144 grid")
    _out("  - Seconds per app CATEGORY only (never window titles or file names)")
    _out("  - Machine hygiene signals: uptime, clutter counts, Trash size, disk usage")
    _out("  - Stress readings you enable, and a local SQLite file in your data folder")
    _out("  - Signature color derived from categories you use (no content)")
    _out("Never collected: window titles, file names, URLs, clipboard, screen contents,")
    _out("process names, usernames, hostnames, or keystrokes. Lore has no network code.")
    if not args.yes:
        if not sys.stdin.isatty():
            raise UserError("Consent is required. Run `lore init --yes` for non-interactive setup.")
        try:
            answer = input("Enable local collection now? [y/N] ").strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("y", "yes"):
            raise UserError("No consent given. Nothing was enabled.")
    paths.ensure_dirs()
    text = config.dump_default().replace("consent = false", "consent = true", 1)
    cfg_file.write_text(text, encoding="utf-8")
    clock = SystemClock()
    repo = _open_repo(clock)
    ensure_install_id(repo, clock)
    repo.close()
    _out(f"Wrote {cfg_file.as_posix()}")
    _out(f"Created {paths.db_path().as_posix()}")
    _out("Next: run `lore doctor`, then `lore run` (or `lore run --once`).")
    return 0


def _build_daemon(cfg: Config, repo: Repository, clock: Clock) -> object:
    from lore.collect.base import ActivityGate
    from lore.collect.health import HealthCollector
    from lore.collect.mouse import MouseCollector
    from lore.collect.scheduler import Daemon
    from lore.collect.stress_sources import collect_stress
    from lore.collect.window import WindowCollector

    gate = ActivityGate()
    collectors: list[Any] = []
    if cfg.privacy.consent:
        if cfg.privacy.collect_mouse:
            collectors.append(MouseCollector(idle_seconds=cfg.model.idle_seconds, gate=gate))
        if cfg.privacy.collect_apps:
            collectors.append(
                WindowCollector(
                    gate=gate,
                    idle_seconds=cfg.model.idle_seconds,
                    count_always=not cfg.privacy.collect_mouse,
                )
            )
    health = (
        HealthCollector(repo=repo, clock=clock)
        if cfg.privacy.consent and cfg.privacy.collect_health
        else None
    )

    def renderer() -> Path:
        target = timestamped_wallpaper_path(clock)
        path = render_from_repo(cfg, repo, clock, out=target)
        try:
            palette = _palette_for(cfg, repo, clock, None, None)
            _do_export(cfg, palette, _export_dir(cfg), list(cfg.export.targets))
        except Exception:
            logger.exception("export step failed")
        return path

    def setter(path: Path) -> None:
        result = set_wallpaper(path)
        logger.info("wallpaper setter %s ok=%s %s", result.method, result.ok, result.detail)
        prune_wallpapers(path.parent)

    def stress_sources() -> dict[str, Any]:
        return collect_stress(cfg.stress, clock.now())

    return Daemon(
        cfg=cfg,
        repo=repo,
        collectors=collectors,
        stress_sources=stress_sources,
        clock=clock,
        renderer=renderer,
        setter=setter,
        health=health,
    )


def cmd_run(args: argparse.Namespace) -> int:
    cfg = _load_config()
    if not cfg.privacy.consent:
        raise UserError("Collection is not enabled. Run `lore init` first.")
    clock = SystemClock()
    repo = _open_repo(clock)
    daemon = _build_daemon(cfg, repo, clock)
    collectors = getattr(daemon, "collectors", [])
    for collector in collectors:
        ok, reason = collector.available()
        if ok:
            collector.start()
        else:
            logger.info("collector %s unavailable: %s", collector.name, reason)
    try:
        if args.once:
            report = daemon.tick()  # type: ignore[attr-defined]
            _out(
                f"Tick complete: flushed={report.flushed} opened={report.opened} "
                f"healed={report.healed} rendered={report.rendered}"
            )
            if report.errors:
                for error in report.errors:
                    _err(f"step error: {error}")
            return 0
        import signal

        def _stop(_signum: int, _frame: object) -> None:
            daemon.stop()  # type: ignore[attr-defined]

        for name in ("SIGINT", "SIGTERM"):
            signame = getattr(signal, name, None)
            if signame is not None:
                with contextlib.suppress(ValueError, OSError):
                    signal.signal(signame, _stop)
        _out("Lore is running. Press Ctrl+C to stop.")
        daemon.run_forever()  # type: ignore[attr-defined]
        return 0
    finally:
        for collector in collectors:
            try:
                collector.stop()
            except Exception:
                logger.debug("collector stop failed", exc_info=True)
        repo.close()


def cmd_render(args: argparse.Namespace) -> int:
    cfg = _load_config()
    clock = SystemClock()
    width, height = _parse_size(args.size, (0, 0)) if args.size else (None, None)
    if args.demo_state:
        with tempfile.TemporaryDirectory() as tmp:
            _, repo, _ = _make_demo(Path(tmp), 60, 7, "coder")
            try:
                target = render_from_repo(
                    cfg,
                    repo,
                    clock,
                    out=args.out,
                    style=args.style,
                    mode=args.mode,
                    as_of=args.as_of,
                    fast=args.fast,
                    seed=args.seed,
                    width=width,
                    height=height,
                )
            finally:
                repo.close()
            _out(target.as_posix())
            return 0
    repo = _open_repo(clock)
    try:
        target = render_from_repo(
            cfg,
            repo,
            clock,
            out=args.out,
            style=args.style,
            mode=args.mode,
            as_of=args.as_of,
            fast=args.fast,
            seed=args.seed,
            width=width,
            height=height,
        )
    finally:
        repo.close()
    _out(target.as_posix())
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    cfg = _load_config()
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        target = timestamped_wallpaper_path(clock)
        path = render_from_repo(cfg, repo, clock, out=target)
    finally:
        repo.close()
    result = set_wallpaper(path)
    prune_wallpapers(path.parent)
    if result.ok:
        _out(f"Wallpaper set with {result.method}: {path.as_posix()}")
    else:
        _out(f"Image saved to {path.as_posix()}, but {result.method} failed: {result.detail}")
    return 0


def _status_bar(value: float, width: int = 20) -> str:
    clamped = float(np.clip(value, 0.0, 1.0))
    filled = int(round(clamped * width))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def cmd_status(args: argparse.Namespace) -> int:
    cfg = _load_config()
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        today = clock.today()
        wear = compute_wear(repo, today, cfg.model)
        active_hours = repo.total_active_seconds(until_day=today) / 3600.0
        neglect = repo.latest_neglect_index(0.0)
        dust = compute_dust_level(repo, clock, cfg.model.dust_full_days)
        events = repo.all_events()
        open_cracks = sum(1 for event in events if event.healed_at is None)
        gold_scars = sum(1 for event in events if event.healed_at is not None)
        palette = _palette_for(cfg, repo, clock, None, None)
        payload = {
            "maturity": round(wear.maturity, 4),
            "active_hours": round(active_hours, 2),
            "neglect": round(neglect, 4),
            "dust": round(dust, 4),
            "open_cracks": open_cracks,
            "gold_scars": gold_scars,
            "signature_hue": round(palette.hue, 2),
            "mode": palette.mode,
            "palette": palette.as_dict(),
            "template": palette.mode,
        }
    finally:
        repo.close()
    if args.json:
        _out(json.dumps(payload, indent=2))
        return 0
    _out("Lore status")
    _out(f"  maturity      : {wear.maturity * 100:.1f}% ({active_hours:.1f} active hours)")
    _out(f"  neglect index : {_status_bar(neglect)} {neglect:.2f}")
    _out(f"  dust level    : {_status_bar(dust / 0.65)} {dust:.2f}")
    _out(f"  open cracks   : {open_cracks}")
    _out(f"  gold scars    : {gold_scars}")
    _out(f"  signature hue : {palette.hue:.1f} deg ({palette.mode})")
    _out("  palette       :")
    _out("  " + ansi_preview(palette).splitlines()[0])
    _out("  " + " ".join(palette.ansi))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    cfg = _load_config()
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        palette = _palette_for(cfg, repo, clock, None, None)
    finally:
        repo.close()
    raw_targets: list[Any] = list(args.target or [])
    targets = [
        name
        for group in raw_targets
        for name in ([group] if isinstance(group, str) else list(group))
    ] or list(cfg.export.targets)
    if any(name == "all" for name in targets):
        targets = ["all"]
    out_dir = Path(args.out) if args.out else _export_dir(cfg)
    written = _do_export(cfg, palette, out_dir, targets)
    for path in written:
        _out(path.as_posix())
    return 0


def cmd_timelapse(args: argparse.Namespace) -> int:
    cfg = _load_config()
    clock = SystemClock()
    width, height = _parse_size(args.size, (640, 360))
    repo = _open_repo(clock)
    try:
        target = render_timelapse(
            repo,
            clock,
            cfg,
            days=int(args.days),
            fps=float(args.fps),
            size=(width, height),
            out=args.out,
            seed=args.seed,
            fast=True,
        )
    finally:
        repo.close()
    _out(target.as_posix())
    return 0


def _make_demo(out_dir: Path, days: int, seed: int, persona: str) -> tuple[Path, Repository, Clock]:
    if persona not in PERSONAS:
        raise UserError(f"unknown persona {persona!r}; choose from {', '.join(PERSONAS)}")
    if days < 1 or days > 3650:
        raise UserError("--days must be between 1 and 3650")
    out_dir.mkdir(parents=True, exist_ok=True)
    template = config.dump_default().replace("consent = false", "consent = true", 1)
    (out_dir / "lore.toml").write_text(template, encoding="utf-8")
    db_file = out_dir / "lore.sqlite"
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_file) + suffix)
        if candidate.exists():
            candidate.unlink()
    today = SystemClock().today()
    clock = make_demo_clock(today)
    repo = Repository(db_file, clock=clock)
    simulate(repo, clock, days, seed, persona)
    repo.set_meta("install_id", str(int(derive(seed, "install").integers(1, 2**62))))
    return out_dir, repo, clock


def cmd_demo(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    _, repo, _ = _make_demo(out_dir, int(args.days), int(args.seed), str(args.persona))
    stats = repo.stats()
    repo.close()
    shown = out_dir.as_posix()
    _out(
        f"Demo data written to {shown}: {stats.days} days, persona={args.persona}, "
        f"seed={args.seed}, {stats.counts['stress_events']} stress events."
    )
    _out("The real database was not touched. Try:")
    _out(f"  LORE_HOME={shown} lore render --out aged.png")
    _out(f"  LORE_HOME={shown} lore timelapse --days 60 --out timelapse.gif")
    _out(f"  LORE_HOME={shown} lore status")
    return 0


def cmd_wipe(args: argparse.Namespace) -> int:
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        repo.add_ritual("wipe", int(clock.now()))
    finally:
        repo.close()
    _out("Wiped. Dust is gone for now; it will return slowly, the way dust does.")
    return 0


def cmd_tidy(args: argparse.Namespace) -> int:
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        repo.add_ritual("tidy", int(clock.now()))
    finally:
        repo.close()
    _out("Tidied. The moss will recede over the next days, not at once.")
    return 0


def cmd_pause(args: argparse.Namespace) -> int:
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        repo.set_meta("paused", "1")
    finally:
        repo.close()
    _out("Paused. Lore will not collect or render until `lore resume`.")
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    clock = SystemClock()
    repo = _open_repo(clock)
    try:
        repo.set_meta("paused", "0")
    finally:
        repo.close()
    _out("Resumed.")
    return 0


def _ascii_heatmap(grid: np.ndarray, cols: int = 80, rows: int = 22) -> list[str]:
    from PIL import Image

    total = grid.astype(np.float64)
    if float(np.max(total)) <= 0:
        return [" " * cols for _ in range(rows)]
    small = Image.fromarray(total.astype(np.float32)).resize((cols, rows), Image.Resampling.BOX)
    values = np.asarray(small, dtype=np.float32)
    peak = float(np.max(values))
    lines: list[str] = []
    for row in values:
        line = []
        for value in row:
            normalized = float(value) / peak if peak > 0 else 0.0
            index = int(min(max(normalized, 0.0), 0.999) * len(HEATMAP_RAMP))
            line.append(HEATMAP_RAMP[index])
        lines.append("".join(line))
    return lines


def cmd_privacy(args: argparse.Namespace) -> int:
    clock = SystemClock()
    db_file = paths.db_path()
    if not db_file.exists():
        _out(f"No database yet at {db_file.as_posix()}. Nothing has been collected.")
        _out("To remove stored data at any time: lore purge --yes")
        return 0
    repo = _open_repo(clock)
    try:
        stats = repo.stats()
        categories = repo.list_categories()
        days = repo.list_days()
        combined = np.zeros((GRID_H, GRID_W), dtype=np.float64)
        for day in days:
            grid = repo.get_day_grid(day, "traffic")
            if grid is not None:
                combined += grid.astype(np.float64)
    finally:
        repo.close()
    _out("Lore privacy report")
    _out(f"  database : {stats.path} ({stats.size_bytes / 1024:.1f} KB)")
    _out(f"  date range: {stats.first_day or '-'} .. {stats.last_day or '-'} ({stats.days} days)")
    _out("  row counts:")
    for table, count in stats.counts.items():
        _out(f"    {table:<16} {count}")
    _out(f"  app categories seen: {', '.join(categories) if categories else '-'}")
    _out("  stored fields: coarse 256x144 pointer grids per day (traffic, dwell, clicks),")
    _out("  seconds per app category per day, active seconds, hygiene numbers, stress")
    _out("  events (geometry only, no paths), ritual timestamps.")
    _out("  never stored: window titles, file names, URLs, clipboard, screenshots,")
    _out("  process names, usernames, hostnames, IP/MAC addresses.")
    _out("  aggregated traffic heatmap (all days, 80x22):")
    for line in _ascii_heatmap(combined):
        _out("    " + line)
    _out("  delete everything: lore purge --yes")
    return 0


def cmd_purge(args: argparse.Namespace) -> int:
    db_file = paths.db_path()
    if not args.yes:
        if not sys.stdin.isatty():
            raise UserError("Pass --yes to purge without confirmation.")
        try:
            answer = input("Delete the Lore database? This cannot be undone. [y/N] ").strip()
        except EOFError:
            answer = ""
        if answer.lower() not in ("y", "yes"):
            raise UserError("Purge cancelled. Nothing was deleted.")
    removed = False
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_file) + suffix)
        if candidate.exists():
            candidate.unlink()
            removed = True
    if removed:
        _out(f"Database deleted: {db_file.as_posix()}. The next render is pristine.")
    else:
        _out(f"Nothing to purge at {db_file.as_posix()}.")
    return 0


def cmd_autostart(args: argparse.Namespace) -> int:
    from lore.desktop import autostart

    action = getattr(args, "autostart_action", None)
    if action == "enable":
        _out(autostart.enable())
        return 0
    if action == "disable":
        _out(autostart.disable())
        return 0
    if action == "status":
        enabled, detail = autostart.status()
        _out(f"autostart: {'enabled' if enabled else 'disabled'} ({detail})")
        return 0
    raise UserError(f"unknown autostart action {action!r}")


def cmd_doctor(args: argparse.Namespace) -> int:
    from lore.collect.mouse import MouseCollector
    from lore.collect.window import window_available

    lines: list[str] = []
    mouse_ok, mouse_reason = MouseCollector().available()
    if mouse_ok:
        lines.append("mouse collector : ok")
    else:
        lines.append(
            f"mouse collector : missing - {mouse_reason}; fix: pip install lore-desktop[collect]"
        )
    window_ok, window_reason = window_available()
    if window_ok:
        lines.append("window collector: ok")
    else:
        lines.append(
            f"window collector: missing - {window_reason}; fix: install xdotool or run on X11"
        )
    wp_ok, wp_method, wp_advice = wallpaper_method()
    if wp_ok:
        lines.append(f"wallpaper method: ok ({wp_method})")
    else:
        lines.append(f"wallpaper method: missing - {wp_advice}")
    display = detect_display_size()
    if display:
        lines.append(f"display size    : ok ({display[0]}x{display[1]})")
    else:
        lines.append(
            "display size    : missing - fix: set render.width and render.height in lore.toml"
        )
    psutil_ok = importlib.util.find_spec("psutil") is not None
    lines.append(
        "psutil          : ok"
        if psutil_ok
        else "psutil          : missing - fix: pip install lore-desktop[collect]"
    )
    git_path = shutil.which("git")
    lines.append(
        f"git             : ok ({git_path})"
        if git_path
        else "git             : missing - fix: install git for optional git stress sources"
    )
    writable = True
    try:
        paths.ensure_dirs()
        probe = paths.cache_dir() / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except Exception:
        writable = False
    lines.append(
        f"writable dirs   : ok ({paths.data_dir().as_posix()})"
        if writable
        else "writable dirs   : missing - fix: check permissions for the Lore directories"
    )
    for line in lines:
        _out(line)
    return 0


# ------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser for the lore command."""
    parser = argparse.ArgumentParser(
        prog="lore", description="Your desktop has lore. It ages with how you actually use it."
    )
    parser.add_argument("--version", action="version", version=f"lore {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging and tracebacks")
    parser.add_argument("--home", metavar="PATH", default=None, help="use PATH as LORE_HOME")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="explain privacy, ask consent, write config and database")
    p_init.add_argument("--yes", action="store_true", help="give consent non-interactively")

    p_run = sub.add_parser("run", help="run the collection and render daemon")
    p_run.add_argument("--foreground", action="store_true", help="run in the foreground (default)")
    p_run.add_argument("--once", action="store_true", help="run one collect/evaluate/render cycle")

    p_render = sub.add_parser("render", help="render the wallpaper without applying it")
    p_render.add_argument("--out", metavar="PATH", default=None)
    p_render.add_argument("--size", metavar="WxH", default=None)
    p_render.add_argument("--style", choices=STYLES, default=None)
    p_render.add_argument("--mode", choices=("dark", "light"), default=None)
    p_render.add_argument("--as-of", dest="as_of", metavar="YYYY-MM-DD", default=None)
    p_render.add_argument("--fast", action="store_true", help="render at half resolution")
    p_render.add_argument("--seed", type=int, default=None)
    p_render.add_argument("--demo-state", action="store_true", help="render from a 60-day demo")

    sub.add_parser("apply", help="render and set the desktop wallpaper")

    p_status = sub.add_parser("status", help="show wear, neglect, cracks and the palette")
    p_status.add_argument("--json", action="store_true")

    p_export = sub.add_parser("export", help="export themes")
    p_export.add_argument("--target", action="extend", nargs="+", default=None)
    p_export.add_argument("--out", metavar="DIR", default=None)

    p_lapse = sub.add_parser("timelapse", help="render the aging process as a GIF")
    p_lapse.add_argument("--days", type=int, default=90)
    p_lapse.add_argument("--fps", type=float, default=10.0)
    p_lapse.add_argument("--size", metavar="WxH", default="640x360")
    p_lapse.add_argument("--out", metavar="FILE", default=None)
    p_lapse.add_argument("--seed", type=int, default=None)

    p_demo = sub.add_parser("demo", help="create an isolated demo home with simulated data")
    p_demo.add_argument("--days", type=int, default=120)
    p_demo.add_argument("--seed", type=int, default=7)
    p_demo.add_argument("--persona", choices=tuple(PERSONAS), default="coder")
    p_demo.add_argument("--out", metavar="DIR", default="./demo-data")

    sub.add_parser("wipe", help="record a wipe ritual (resets dust)")
    sub.add_parser("tidy", help="record a tidy ritual (moss recedes over days)")
    sub.add_parser("pause", help="pause collection and rendering")
    sub.add_parser("resume", help="resume collection and rendering")
    sub.add_parser("privacy", help="show exactly what is stored, with a heatmap")

    p_purge = sub.add_parser("purge", help="delete the database")
    p_purge.add_argument("--yes", action="store_true")

    sub.add_parser("doctor", help="report availability of each capability")

    p_autostart = sub.add_parser(
        "autostart", help="enable, disable or inspect desktop autostart for the daemon"
    )
    autostart_sub = p_autostart.add_subparsers(dest="autostart_action", required=True)
    autostart_sub.add_parser("enable", help="install and enable autostart")
    autostart_sub.add_parser("disable", help="remove autostart")
    autostart_sub.add_parser("status", help="show whether autostart is installed")
    return parser


HANDLERS = {
    "init": cmd_init,
    "run": cmd_run,
    "render": cmd_render,
    "apply": cmd_apply,
    "status": cmd_status,
    "export": cmd_export,
    "timelapse": cmd_timelapse,
    "demo": cmd_demo,
    "wipe": cmd_wipe,
    "tidy": cmd_tidy,
    "pause": cmd_pause,
    "resume": cmd_resume,
    "privacy": cmd_privacy,
    "purge": cmd_purge,
    "doctor": cmd_doctor,
    "autostart": cmd_autostart,
}


def main(argv: list[str] | None = None) -> int:
    """Entry point for the lore command; returns the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.home:
        os.environ["LORE_HOME"] = str(Path(args.home).expanduser())
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="lore: %(levelname)s %(message)s",
        stream=sys.stderr,
    )
    handler = HANDLERS[args.command]
    try:
        return int(handler(args))
    except (ConfigError, UserError) as exc:
        _err(f"error: {exc}")
        return 2
    except BrokenPipeError:
        return 0
    except _INTERRUPT_EXC:
        _err("interrupted")
        return 1
    except Exception as exc:
        if args.verbose:
            raise
        _err(f"error: {exc}")
        return 1


__all__ = ["EXPORTERS", "build_parser", "main", "palette_from_hue"]


if __name__ == "__main__":
    sys.exit(main())
