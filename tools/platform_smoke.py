"""Platform smoke test: run collectors, wallpaper setters and exports for real.

Usage:
    python tools/platform_smoke.py [--label NAME] [--json PATH]

Every check prints one line with status ``ok``, ``missing``, ``skipped`` or ``error``.
The script exits 0 when every check ran (even if a desktop feature is missing on this
machine) and exits 1 when a check raised an unexpected error. Only categories, counts
and tool names are printed; window titles, file names and home paths never are.

On win32 the script does not call the wallpaper setter, so a developer desktop is not
changed; the doctor check still reports the method.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

try:  # Python 3.11+
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10
    tomllib = None  # type: ignore[assignment]

TOOLS = (
    "xdotool",
    "xprop",
    "feh",
    "gsettings",
    "plasma-apply-wallpaperimage",
    "xfconf-query",
    "swaymsg",
    "xrandr",
    "osascript",
    "weston",
    "systemctl",
)
RESULTS: list[dict[str, str]] = []


def _redact(text: str) -> str:
    home = str(Path.home())
    cleaned = text.replace(home, "~") if home else text
    return " ".join(cleaned.split())[:300]


def record(name: str, status: str, detail: str) -> None:
    """Print one result line and store it for the JSON report."""
    safe = _redact(detail)
    RESULTS.append({"name": name, "status": status, "detail": safe})
    print(f"[{status:7s}] {name}: {safe}", flush=True)  # noqa: T201


def _run_cli(
    args: list[str], home: Path, timeout: float = 120.0
) -> subprocess.CompletedProcess[str]:
    """Run a CLI command with a given LORE_HOME."""
    env = os.environ.copy()
    env["LORE_HOME"] = str(home)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "lore", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        check=False,
    )


def _validate_export(name: str, text: str) -> str:
    if name in ("json", "vscode", "windows_terminal"):
        data = json.loads(text)
        if not data:
            raise ValueError("empty JSON document")
        return "json parsed"
    if name == "alacritty":
        if tomllib is not None:
            data = tomllib.loads(text)
            if not data:
                raise ValueError("empty TOML document")
            return "toml parsed"
        return "non-empty"
    if name == "css":
        if ":root" not in text or "--lore-" not in text:
            raise ValueError("missing CSS block or custom property")
        return "css markers present"
    if name == "gtk":
        if "@define-color" not in text:
            raise ValueError("missing GTK @define-color entries")
        return "gtk entries present"
    if name == "terminal":
        if "\x1b[" not in text or "48;2" not in text:
            raise ValueError("missing ANSI escape sequence")
        return "ANSI escapes present"
    if name == "kitty":
        lowered = text.lower()
        if "background" not in lowered or "foreground" not in lowered:
            raise ValueError("missing kitty colour keys")
        return "kitty keys present"
    if name == "xresources":
        if "*.background:" not in text:
            raise ValueError("missing Xresources background line")
        return "Xresources keys present"
    if not text.strip():
        raise ValueError("empty file")
    return "non-empty"


def check_exports_and_render(tmp: Path) -> Path | None:
    """Run init, export --target all and a small render through the real CLI."""
    home = tmp / "home"
    out_dir = tmp / "exports"
    png_path = tmp / "wallpaper.png"
    try:
        init = _run_cli(["init", "--yes"], home)
        if init.returncode != 0:
            record("cli.init", "error", init.stderr.strip() or "lore init --yes failed")
            return None
        record("cli.init", "ok", "config and database created in a temp LORE_HOME")
    except Exception as exc:
        record("cli.init", "error", f"{type(exc).__name__}: {exc}")
        return None

    try:
        render = _run_cli(["render", "--size", "320x180", "--out", str(png_path)], home)
        if render.returncode != 0 or not png_path.exists():
            record("render", "error", render.stderr.strip() or "lore render failed")
            png_path = None
        else:
            record("render", "ok", f"320x180 PNG, {png_path.stat().st_size} bytes")
    except Exception as exc:
        record("render", "error", f"{type(exc).__name__}: {exc}")
        png_path = None

    try:
        export = _run_cli(["export", "--target", "all", "--out", str(out_dir)], home)
        if export.returncode != 0:
            record("exports", "error", export.stderr.strip() or "lore export --target all failed")
            return png_path
        from lore.export import EXPORTERS

        for name, exporter in EXPORTERS.items():
            path = out_dir / exporter.filename
            if not path.exists():
                record(f"export.{name}", "error", f"{exporter.filename} was not written")
                continue
            text = path.read_text(encoding="utf-8")
            try:
                detail = _validate_export(name, text)
            except Exception as exc:
                record(f"export.{name}", "error", f"{exporter.filename}: {exc}")
                continue
            record(f"export.{name}", "ok", f"{exporter.filename}, {len(text)} bytes, {detail}")
    except Exception as exc:
        record("exports", "error", f"{type(exc).__name__}: {exc}")
    return png_path


def check_wallpaper(png_path: Path | None) -> None:
    """Report doctor state for the wallpaper method, then try to set the wallpaper."""
    from lore.desktop.wallpaper import detect_display_size, set_wallpaper, wallpaper_method

    try:
        ok, method, advice = wallpaper_method()
        detail = method if not advice else f"{method}; {advice}"
        record("wallpaper.method", "ok" if ok else "missing", detail)
    except Exception as exc:
        record("wallpaper.method", "error", f"{type(exc).__name__}: {exc}")
    try:
        size = detect_display_size()
        if size is None:
            record("display.size", "missing", "display size not detected")
        else:
            record("display.size", "ok", f"{size[0]}x{size[1]}")
    except Exception as exc:
        record("display.size", "error", f"{type(exc).__name__}: {exc}")
    if sys.platform == "win32":
        record(
            "wallpaper.set",
            "skipped",
            "win32 skipped by the smoke script so the local desktop is not changed",
        )
        return
    if png_path is None:
        record("wallpaper.set", "error", "no rendered PNG to set")
        return
    try:
        result = set_wallpaper(png_path)
        detail = f"method={result.method} detail={result.detail or 'ok'}"
        record("wallpaper.set", "ok" if result.ok else "missing", detail)
    except Exception as exc:
        record("wallpaper.set", "error", f"{type(exc).__name__}: {exc}")


def check_collectors() -> None:
    """Exercise the mouse, window, health and stress paths on this machine."""
    from lore.collect.base import ActivityGate
    from lore.collect.health import HealthCollector
    from lore.collect.mouse import MouseCollector
    from lore.collect.stress_sources import custom_severity, disk_reading
    from lore.collect.window import probe_active_process, window_available
    from lore.model.categories import categorize

    try:
        mouse = MouseCollector(gate=ActivityGate())
        ok, reason = mouse.available()
        if not ok:
            record("collector.mouse", "missing", reason)
        else:
            mouse.start()
            time.sleep(1.5)
            batch = mouse.drain()
            mouse.stop()
            start_error = str(getattr(mouse, "_reason", "") or "")
            if start_error:
                record("collector.mouse", "missing", f"listener did not start: {start_error}")
            else:
                cells = int(batch.traffic.sum()) if batch.traffic is not None else 0
                record(
                    "collector.mouse",
                    "ok",
                    f"listener started; traffic cells in 1.5 s={cells}",
                )
    except Exception as exc:
        record("collector.mouse", "error", f"{type(exc).__name__}: {exc}")

    try:
        ok, reason = window_available()
        if not ok:
            record("collector.window", "missing", reason)
        else:
            categories: list[str] = []
            for _ in range(3):
                name = probe_active_process()
                if name:
                    categories.append(categorize(name))
                time.sleep(0.5)
            if categories:
                record(
                    "collector.window",
                    "ok",
                    "probe returned categories: " + ",".join(sorted(set(categories))),
                )
            else:
                record(
                    "collector.window",
                    "ok",
                    "probe available; no foreground window during 1.5 s sample",
                )
    except Exception as exc:
        record("collector.window", "error", f"{type(exc).__name__}: {exc}")

    try:
        signals = HealthCollector().poll()
        record(
            "collector.health",
            "ok",
            f"uptime_days={signals.uptime_days:.1f} downloads_old={signals.downloads_old_files}"
            f" desktop_files={signals.desktop_files} trash_mb={signals.trash_mb:.1f}"
            f" disk_used={signals.disk_used_fraction:.2f}",
        )
    except Exception as exc:
        record("collector.health", "error", f"{type(exc).__name__}: {exc}")

    try:
        disk = disk_reading()
        record("stress.disk", "ok", f"severity={disk.severity:.2f}")
    except Exception as exc:
        record("stress.disk", "error", f"{type(exc).__name__}: {exc}")
    try:
        value = custom_severity(
            "smoke",
            [sys.executable, "-c", "print(2.0)"],
            maximum=4.0,
        )
        status = "ok" if abs(value - 0.5) < 1e-6 else "error"
        record("stress.custom", status, f"severity={value:.2f} (expected 0.50)")
    except Exception as exc:
        record("stress.custom", "error", f"{type(exc).__name__}: {exc}")


def _environment() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "python": sys.version.split()[0],
        "session_type": os.environ.get("XDG_SESSION_TYPE", ""),
        "desktop_env": os.environ.get("XDG_CURRENT_DESKTOP", ""),
        "has_display": bool(os.environ.get("DISPLAY")),
        "has_wayland_display": bool(os.environ.get("WAYLAND_DISPLAY")),
        "tools": {name: bool(shutil.which(name)) for name in TOOLS},
    }


def main(argv: list[str] | None = None) -> int:
    """Run all checks, print a summary and optionally write a JSON report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="", help="label for the JSON report")
    parser.add_argument("--json", metavar="PATH", default=None, help="write results as JSON")
    args = parser.parse_args(argv)
    env = _environment()
    label = args.label or f"{env['system'].lower()}-{env['session_type'] or 'session'}"
    print(f"platform smoke: {label} ({env['platform']}, python {env['python']})", flush=True)  # noqa: T201
    print(  # noqa: T201
        "session: type={session_type!r} desktop={desktop_env!r} display={has_display}"
        " wayland_display={has_wayland_display}".format(**env),
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="lore-smoke-") as tmp:
        png_path = check_exports_and_render(Path(tmp))
        check_wallpaper(png_path)
        check_collectors()
    counts: dict[str, int] = {}
    for item in RESULTS:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    summary = ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
    print(f"summary: {len(RESULTS)} checks ({summary})", flush=True)  # noqa: T201
    if args.json:
        report = {"label": label, "environment": env, "summary": counts, "results": RESULTS}
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 1 if counts.get("error", 0) else 0


if __name__ == "__main__":
    sys.exit(main())
