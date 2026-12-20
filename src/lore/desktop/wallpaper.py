"""Set the desktop wallpaper per OS and detect the display size."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from lore.clock import Clock
from lore.paths import cache_dir

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5.0
WALLPAPER_KEEP = 3


@dataclass(frozen=True)
class SetResult:
    """Outcome of a wallpaper set attempt."""

    ok: bool
    method: str
    detail: str


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, shell=False, check=False
    )


def _desktop_env() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "").lower()


def detect_display_size() -> tuple[int, int] | None:
    """Return the primary display size in pixels when it can be detected."""
    try:
        if sys.platform == "win32":
            import ctypes

            user32 = ctypes.windll.user32
            width = int(user32.GetSystemMetrics(0))
            height = int(user32.GetSystemMetrics(1))
            if width > 0 and height > 0:
                return width, height
            return None
        if sys.platform == "darwin":
            return None
        if shutil.which("xrandr") is None:
            return None
        result = _run(["xrandr", "--query"])
        if result.returncode != 0:
            return None
        match = re.search(r"current\s+(\d+)\s*x\s*(\d+)", result.stdout)
        if match:
            return int(match.group(1)), int(match.group(2))
    except Exception:
        logger.debug("display size detection failed", exc_info=True)
    return None


def _linux_candidates(path: Path) -> list[tuple[str, list[str]]]:
    uri = path.as_uri()
    text = str(path)
    env = _desktop_env()
    candidates: list[tuple[str, list[str]]] = []
    if any(name in env for name in ("gnome", "cinnamon", "budgie", "unity", "pantheon")):
        candidates.append(
            ("gsettings", ["gsettings", "set", "org.gnome.desktop.background", "picture-uri", uri])
        )
        candidates.append(
            (
                "gsettings",
                [
                    "gsettings",
                    "set",
                    "org.gnome.desktop.background",
                    "picture-uri-dark",
                    uri,
                ],
            )
        )
    if "kde" in env and shutil.which("plasma-apply-wallpaperimage"):
        candidates.append(("plasma-apply-wallpaperimage", ["plasma-apply-wallpaperimage", text]))
    if "xfce" in env and shutil.which("xfconf-query"):
        candidates.append(
            (
                "xfconf-query",
                [
                    "xfconf-query",
                    "-c",
                    "xfce4-desktop",
                    "-p",
                    "/backdrop/screen0/monitor0/workspace0/last-image",
                    "-s",
                    text,
                ],
            )
        )
    if "sway" in env and shutil.which("swaymsg"):
        candidates.append(("swaymsg", ["swaymsg", "output", "*", "bg", text, "fill"]))
    if shutil.which("feh"):
        candidates.append(("feh", ["feh", "--bg-fill", text]))
    return candidates


def set_wallpaper(path: Path | str) -> SetResult:
    """Set the wallpaper; never raises, always returns a SetResult."""
    target = Path(path)
    try:
        resolved = target.resolve()
        if not resolved.exists():
            return SetResult(False, "none", f"file not found: {resolved}")
        if sys.platform == "win32":
            import ctypes

            ok = ctypes.windll.user32.SystemParametersInfoW(0x0014, 0, str(resolved), 3)
            detail = "ok" if ok else "SystemParametersInfoW returned 0"
            return SetResult(bool(ok), "win32-SystemParametersInfoW", detail)
        if sys.platform == "darwin":
            text = str(resolved)
            if '"' in text or "\n" in text or "\r" in text:
                return SetResult(False, "macos-osascript", "path contains unsupported characters")
            script = (
                'tell application "System Events" to tell every desktop '
                f'to set picture to POSIX file "{text}"'
            )
            result = _run(["osascript", "-e", script])
            detail = result.stderr.strip() or "ok"
            return SetResult(result.returncode == 0, "macos-osascript", detail)
        if not _desktop_env():
            return SetResult(
                False,
                "none",
                "XDG_CURRENT_DESKTOP is not set; image saved, set it manually or install feh",
            )
        attempts: list[str] = []
        for method, cmd in _linux_candidates(resolved):
            if not shutil.which(cmd[0]):
                continue
            result = _run(cmd)
            attempts.append(method)
            if result.returncode == 0:
                return SetResult(True, method, "ok")
        advice = (
            "no supported wallpaper setter succeeded ("
            + (", ".join(attempts) if attempts else "none found")
            + "); install feh for a fallback"
        )
        return SetResult(False, "none", advice)
    except Exception as exc:
        logger.debug("set_wallpaper failed", exc_info=True)
        return SetResult(False, "error", str(exc))


def wallpaper_method() -> tuple[bool, str, str]:
    """Return (available, method, advice) for doctor output."""
    if sys.platform == "win32":
        return True, "win32-SystemParametersInfoW", ""
    if sys.platform == "darwin":
        if shutil.which("osascript"):
            return True, "macos-osascript", ""
        return False, "missing", "osascript is not on PATH"
    env = _desktop_env()
    if "gnome" in env or "cinnamon" in env or "budgie" in env:
        if shutil.which("gsettings"):
            return True, "gsettings", ""
        return False, "missing", "gsettings is not on PATH"
    if "kde" in env and shutil.which("plasma-apply-wallpaperimage"):
        return True, "plasma-apply-wallpaperimage", ""
    if "xfce" in env and shutil.which("xfconf-query"):
        return True, "xfconf-query", ""
    if "sway" in env and shutil.which("swaymsg"):
        return True, "swaymsg", ""
    if shutil.which("feh"):
        return True, "feh", ""
    return False, "missing", "set XDG_CURRENT_DESKTOP or install feh"


def timestamped_wallpaper_path(clock: Clock, directory: Path | None = None) -> Path:
    """Return a fresh wallpaper-YYYYMMDD-HHMM.png path in the cache directory."""
    import time as _time

    folder = directory if directory is not None else cache_dir()
    stamp = _time.strftime("%Y%m%d-%H%M", _time.gmtime(clock.now()))
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"wallpaper-{stamp}.png"
    counter = 1
    while candidate.exists():
        candidate = folder / f"wallpaper-{stamp}-{counter}.png"
        counter += 1
    return candidate


def prune_wallpapers(directory: Path, keep: int = WALLPAPER_KEEP) -> None:
    """Delete old rendered wallpapers, keeping the newest `keep` files."""
    try:
        files = sorted(directory.glob("wallpaper-*.png"), key=lambda p: p.name)
        for old in files[:-keep] if keep > 0 else files:
            old.unlink(missing_ok=True)
    except Exception:
        logger.debug("wallpaper pruning failed", exc_info=True)
