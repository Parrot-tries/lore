"""Health collector: machine hygiene signals for the neglect index."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from lore.clock import Clock, parse_day
from lore.model.neglect import NeglectSignals

logger = logging.getLogger(__name__)

DOWNLOADS_CAP = 5000
TRASH_CAP = 20000
OLD_FILE_AGE_DAYS = 30.0


def _safe_uptime_days() -> float:
    try:
        import psutil

        return max((time.time() - float(psutil.boot_time())) / 86400.0, 0.0)
    except Exception:
        logger.debug("psutil uptime unavailable", exc_info=True)
    try:
        if sys.platform.startswith("linux"):
            text = Path("/proc/uptime").read_text(encoding="utf-8").split()[0]
            return max(float(text) / 86400.0, 0.0)
        if sys.platform == "win32":
            import ctypes

            milliseconds = ctypes.windll.kernel32.GetTickCount64()
            return max(float(milliseconds) / 86400000.0, 0.0)
        if sys.platform == "darwin":
            result = subprocess.run(
                ["sysctl", "-n", "kern.boottime"],
                capture_output=True,
                text=True,
                timeout=3,
                shell=False,
                check=False,
            )
            text = result.stdout
            if "sec =" in text:
                seconds = int(text.split("sec =")[1].split(",")[0].strip())
                return max((time.time() - seconds) / 86400.0, 0.0)
    except Exception:
        logger.debug("uptime fallback failed", exc_info=True)
    return 0.0


def _count_downloads(directory: Path, now: float) -> int:
    count = 0
    try:
        if not directory.is_dir():
            return 0
        cutoff = now - OLD_FILE_AGE_DAYS * 86400.0
        seen = 0
        for entry in os.scandir(directory):
            seen += 1
            if seen > DOWNLOADS_CAP:
                break
            try:
                if entry.is_file(follow_symlinks=False) and entry.stat().st_mtime < cutoff:
                    count += 1
            except OSError:
                continue
    except Exception:
        logger.debug("downloads scan failed", exc_info=True)
        return 0
    return count


def _count_desktop(directory: Path) -> int:
    count = 0
    try:
        if not directory.is_dir():
            return 0
        for entry in os.scandir(directory):
            name = entry.name
            if name.startswith(".") or name.lower() == "desktop.ini":
                continue
            count += 1
    except Exception:
        logger.debug("desktop scan failed", exc_info=True)
        return 0
    return count


def _default_trash_dir(home: Path) -> Path | None:
    if sys.platform == "win32":
        return None
    if sys.platform == "darwin":
        return home / ".Trash"
    return home / ".local" / "share" / "Trash" / "files"


def _trash_mb(directory: Path | None) -> float:
    if directory is None:
        return 0.0
    total = 0
    seen = 0
    try:
        if not directory.is_dir():
            return 0.0
        for root, _dirs, files in os.walk(directory):
            for name in files:
                seen += 1
                if seen > TRASH_CAP:
                    return total / (1024.0 * 1024.0)
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    continue
    except Exception:
        logger.debug("trash scan failed", exc_info=True)
        return 0.0
    return total / (1024.0 * 1024.0)


def _disk_used_fraction(home: Path) -> float:
    try:
        usage = shutil.disk_usage(home)
        if usage.total <= 0:
            return 0.0
        return float(usage.used) / float(usage.total)
    except Exception:
        logger.debug("disk usage failed", exc_info=True)
        return 0.0


class HealthCollector:
    """Polls machine hygiene signals (never file names)."""

    name = "health"

    def __init__(
        self,
        repo: Any = None,
        clock: Clock | None = None,
        *,
        home: Path | None = None,
        downloads_dir: Path | None = None,
        desktop_dir: Path | None = None,
        trash_dir: Path | None = None,
    ) -> None:
        self.repo = repo
        self.clock = clock
        self.home = Path(home) if home is not None else Path.home()
        self.downloads_dir = (
            Path(downloads_dir) if downloads_dir is not None else self.home / "Downloads"
        )
        self.desktop_dir = Path(desktop_dir) if desktop_dir is not None else self.home / "Desktop"
        self.trash_dir = Path(trash_dir) if trash_dir is not None else _default_trash_dir(self.home)

    def available(self) -> tuple[bool, str]:
        """Health signals work on every platform; some are best effort."""
        return True, ""

    def _days_since_tidy(self, now: float) -> float:
        if self.clock is None:
            return 0.0
        today = self.clock.today()
        if self.repo is not None:
            last = self.repo.last_ritual("tidy")
            if last is not None:
                days = (now - float(last)) / 86400.0
                return float(min(max(days, 0.0), 45.0))
            days_list = self.repo.list_days()
            if days_list:
                delta = (parse_day(today) - parse_day(min(days_list))).days
                return float(min(max(delta, 0), 45))
        return 0.0

    def poll(self, now: float | None = None) -> NeglectSignals:
        """Return the current raw hygiene signals."""
        timestamp = (
            float(self.clock.now())
            if (now is None and self.clock is not None)
            else (time.time() if now is None else float(now))
        )
        try:
            downloads = _count_downloads(self.downloads_dir, timestamp)
            desktop = _count_desktop(self.desktop_dir)
            trash = _trash_mb(self.trash_dir)
            disk = _disk_used_fraction(self.home)
        except Exception:
            logger.debug("health poll failed", exc_info=True)
            downloads, desktop, trash, disk = 0, 0, 0.0, 0.0
        return NeglectSignals(
            uptime_days=_safe_uptime_days(),
            downloads_old_files=downloads,
            desktop_files=desktop,
            trash_mb=trash,
            disk_used_fraction=disk,
            days_since_tidy=self._days_since_tidy(timestamp),
        )


def platform_label() -> str:
    """Return a short platform description for doctor output."""
    return f"{platform.system()} {platform.release()}".strip()
