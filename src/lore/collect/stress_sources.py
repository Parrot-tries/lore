"""Stress sources: disk pressure, optional git dirtiness, custom commands."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from lore.config import StressConfig

logger = logging.getLogger(__name__)

DISK_START = 0.90
DISK_SPAN = 0.08
OUTPUT_CAP = 4096
MAX_GIT_PATHS = 200


@dataclass(frozen=True)
class SourceReading:
    """One severity reading from one stress source."""

    kind: str
    severity: float


def git_key(repo_path: str) -> str:
    """Return the privacy-safe key for a git repository (12 hex chars)."""
    digest = hashlib.blake2b(os.path.abspath(repo_path).encode("utf-8"), digest_size=6)
    return "git:" + digest.hexdigest()


def disk_reading(home: Path | None = None) -> SourceReading:
    """Return the disk-pressure reading (severity rises from 90% to 98% used)."""
    try:
        usage = shutil.disk_usage(home if home is not None else Path.home())
        fraction = float(usage.used) / max(float(usage.total), 1.0)
    except Exception:
        logger.debug("disk reading failed", exc_info=True)
        fraction = 0.0
    severity = float(np.clip((fraction - DISK_START) / DISK_SPAN, 0.0, 1.0))
    return SourceReading("disk", severity)


def _parse_porcelain_paths(stdout: str) -> list[str]:
    paths: list[str] = []
    for line in stdout.splitlines()[:MAX_GIT_PATHS]:
        if len(line) < 4:
            continue
        raw = line[3:].strip()
        if " -> " in raw:
            raw = raw.split(" -> ")[-1].strip()
        raw = raw.strip('"')
        if raw:
            paths.append(raw)
    return paths


def git_dirty_severity(repo_path: str, dirty_days: float, now: float | None = None) -> float:
    """Return severity from the age of the oldest modified file in a dirty repo."""
    try:
        result = subprocess.run(
            ["git", "-C", repo_path, "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
            check=False,
        )
    except Exception:
        logger.debug("git status failed for a configured repo", exc_info=True)
        return 0.0
    if result.returncode != 0 or not result.stdout.strip():
        return 0.0
    oldest: float | None = None
    for relative in _parse_porcelain_paths(result.stdout):
        try:
            mtime = os.stat(os.path.join(repo_path, relative)).st_mtime
        except OSError:
            continue
        oldest = mtime if oldest is None else min(oldest, mtime)
    if oldest is None:
        return 0.0
    timestamp = time.time() if now is None else float(now)
    age_days = max((timestamp - oldest) / 86400.0, 0.0)
    span = max(float(dirty_days) * 2.0, 1e-6)
    return float(np.clip((age_days - 1.0) / span, 0.0, 1.0))


def custom_severity(name: str, command: tuple[str, ...] | list[str], maximum: float) -> float:
    """Run a user-authored command (no shell, 5 s timeout, 4 KB output cap)."""
    del name  # only used for logging context at call sites
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            timeout=5,
            shell=False,
            check=False,
        )
    except Exception:
        logger.debug("custom stress command failed to run", exc_info=True)
        return 0.0
    if result.returncode != 0:
        logger.debug("custom stress command exited with %s", result.returncode)
        return 0.0
    text = result.stdout[:OUTPUT_CAP].decode("utf-8", errors="replace").strip()
    try:
        value = float(text)
    except ValueError:
        logger.debug("custom stress command printed a non-number")
        return 0.0
    if maximum <= 0:
        return 0.0
    return float(np.clip(value / float(maximum), 0.0, 1.0))


def collect_stress(
    cfg: StressConfig, now: float | None = None, home: Path | None = None
) -> dict[str, SourceReading]:
    """Poll every enabled stress source and return readings keyed by stable key."""
    readings: dict[str, SourceReading] = {}
    if cfg.disk_enabled:
        readings["disk"] = disk_reading(home)
    if cfg.git_enabled:
        for repo_path in cfg.git_repos:
            readings[git_key(repo_path)] = SourceReading(
                "git", git_dirty_severity(repo_path, cfg.git_dirty_days, now)
            )
    for custom in cfg.custom:
        readings["cmd:" + custom.name] = SourceReading(
            "custom", custom_severity(custom.name, custom.command, custom.max)
        )
    return readings
