"""Platform directory resolution for Lore."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None


def home_override() -> Path | None:
    """Return the LORE_HOME override directory, or None."""
    return _env_path("LORE_HOME")


def config_dir() -> Path:
    """Return the directory that holds lore.toml."""
    home = home_override()
    if home is not None:
        return home
    if sys.platform == "win32":
        base = _env_path("APPDATA") or Path.home() / "AppData" / "Roaming"
        return base / "lore"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "lore"
    base = _env_path("XDG_CONFIG_HOME") or Path.home() / ".config"
    return base / "lore"


def data_dir() -> Path:
    """Return the directory that holds the database and exported themes."""
    home = home_override()
    if home is not None:
        return home
    if sys.platform == "win32":
        base = _env_path("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return base / "lore"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "lore"
    base = _env_path("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return base / "lore"


def cache_dir() -> Path:
    """Return the directory that holds rendered wallpapers and caches."""
    home = home_override()
    if home is not None:
        return home
    if sys.platform == "win32":
        base = _env_path("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return base / "lore"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "lore"
    base = _env_path("XDG_CACHE_HOME") or Path.home() / ".cache"
    return base / "lore"


def config_path() -> Path:
    """Return the path of lore.toml."""
    return config_dir() / "lore.toml"


def db_path() -> Path:
    """Return the path of lore.sqlite."""
    return data_dir() / "lore.sqlite"


def default_wallpaper_path() -> Path:
    """Return the default wallpaper output path."""
    return cache_dir() / "wallpaper.png"


def default_export_dir() -> Path:
    """Return the default theme export directory."""
    return data_dir() / "exports"


def ensure_dirs() -> None:
    """Create the config, data and cache directories."""
    for directory in (config_dir(), data_dir(), cache_dir()):
        directory.mkdir(parents=True, exist_ok=True)
