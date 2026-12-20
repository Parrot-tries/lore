"""Configuration dataclasses, defaults and validated TOML loading."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 only
    import tomli as tomllib

from lore import paths

logger = logging.getLogger(__name__)


class ConfigError(ValueError):
    """Raised when a configuration value is invalid."""


@dataclass(frozen=True)
class PrivacyConfig:
    """Consent and collector switches."""

    consent: bool = False
    collect_mouse: bool = True
    collect_apps: bool = True
    collect_health: bool = True


@dataclass(frozen=True)
class RenderConfig:
    """Wallpaper render settings."""

    style: str = "slate"
    mode: str = "dark"
    width: int = 0
    height: int = 0
    seed: int = 0
    output: str = ""
    interval_minutes: float = 60
    apply_wallpaper: bool = True


@dataclass(frozen=True)
class EffectsConfig:
    """Effect flags and limits."""

    desire_paths: bool = True
    coffee_rings: bool = True
    click_pits: bool = True
    dust: bool = True
    moss: bool = True
    kintsugi: bool = True
    strength: float = 0.8
    max_moss_coverage: float = 0.35
    legibility_budget: float = 0.085
    safe_zones: tuple[tuple[float, float, float, float], ...] = ((0.02, 0.04, 0.22, 0.60),)


@dataclass(frozen=True)
class ModelConfig:
    """Wear and neglect model settings."""

    half_life_traffic_days: float = 60
    half_life_dwell_days: float = 45
    half_life_clicks_days: float = 30
    maturity_hours: float = 40
    idle_seconds: float = 60
    dust_full_days: float = 30


@dataclass(frozen=True)
class CustomStress:
    """A user-authored stress command."""

    name: str
    command: tuple[str, ...]
    max: float = 1.0


@dataclass(frozen=True)
class StressConfig:
    """Stress source settings."""

    poll_minutes: float = 5
    open_threshold: float = 0.35
    close_threshold: float = 0.15
    confirm_polls: int = 2
    heal_days: float = 3
    disk_enabled: bool = True
    git_enabled: bool = False
    git_repos: tuple[str, ...] = ()
    git_dirty_days: float = 3
    custom: tuple[CustomStress, ...] = ()


@dataclass(frozen=True)
class PaletteConfig:
    """Signature palette settings."""

    enabled: bool = True
    window_days: int = 14
    half_life_days: float = 7
    accent_chroma_floor: float = 0.09


@dataclass(frozen=True)
class ExportConfig:
    """Theme export settings."""

    dir: str = ""
    targets: tuple[str, ...] = ("json", "css", "vscode", "terminal")


@dataclass(frozen=True)
class Config:
    """The full Lore configuration."""

    schema_version: int = 1
    privacy: PrivacyConfig = PrivacyConfig()
    render: RenderConfig = RenderConfig()
    effects: EffectsConfig = EffectsConfig()
    model: ModelConfig = ModelConfig()
    stress: StressConfig = StressConfig()
    palette: PaletteConfig = PaletteConfig()
    export: ExportConfig = ExportConfig()


DEFAULT_TOML = """# lore.toml — everything here is local. Lore has no network code.

schema_version = 1

[privacy]
consent = false              # set to true by `lore init --yes`
collect_mouse = true         # movement, dwell, clicks as a coarse 256x144 grid
collect_apps = true          # seconds per app CATEGORY, never titles
collect_health = true        # uptime, clutter counts, disk, trash sizes

[render]
style = "slate"              # slate | paper | concrete | oak
mode = "dark"                # dark | light
width = 0                    # 0 = auto-detect primary display, else pixels
height = 0
seed = 0                     # 0 = derive from install id (stable per machine)
output = ""                  # default: <cache_dir>/wallpaper.png
interval_minutes = 60        # daemon re-render period
apply_wallpaper = true

[effects]
desire_paths = true
coffee_rings = true
click_pits = true
dust = true
moss = true
kintsugi = true
strength = 0.8               # 0..1 global multiplier for all wear effects
max_moss_coverage = 0.35     # hard cap, fraction of the screen
legibility_budget = 0.085    # max local luminance stddev, see 13.12
safe_zones = [               # normalized rects [x0, y0, x1, y1]; effects fade to 25% inside
  [0.02, 0.04, 0.22, 0.60]   # icon column, left
]

[model]
half_life_traffic_days = 60
half_life_dwell_days = 45
half_life_clicks_days = 30
maturity_hours = 40          # active hours until wear reaches full strength
idle_seconds = 60            # no movement for this long = away
dust_full_days = 30          # days since wipe to reach max dust

[stress]
poll_minutes = 5
open_threshold = 0.35
close_threshold = 0.15
confirm_polls = 2
heal_days = 3                # gold fill animation spans this many days after resolution
disk_enabled = true
git_enabled = false
git_repos = []               # absolute paths; only `git status --porcelain` is run
git_dirty_days = 3
custom = []                  # [[stress.custom]] tables, see 12.5

[palette]
enabled = true
window_days = 14
half_life_days = 7
accent_chroma_floor = 0.09

[export]
dir = ""                     # default: <data_dir>/exports
targets = ["json", "css", "vscode", "terminal"]
"""

STYLES = ("slate", "paper", "concrete", "oak")
MODES = ("dark", "light")
EXPORT_TARGETS = (
    "json",
    "css",
    "vscode",
    "terminal",
    "alacritty",
    "kitty",
    "gtk",
    "windows-terminal",
    "xresources",
)
MAX_SAFE_ZONES = 64


def dump_default() -> str:
    """Return the default configuration template as TOML text."""
    return DEFAULT_TOML


def _check_keys(section: dict[str, Any], name: str, allowed: set[str]) -> None:
    for key in section:
        if key not in allowed:
            logger.warning("config: unknown key %s.%s ignored", name, key)


def _get_bool(section: dict[str, Any], path: str, key: str, default: bool) -> bool:
    if key not in section:
        return default
    value = section[key]
    if not isinstance(value, bool):
        raise ConfigError(f"{path}.{key}: expected a boolean")
    return value


def _get_num(
    section: dict[str, Any],
    path: str,
    key: str,
    default: float,
    lo: float,
    hi: float,
    *,
    integer: bool = False,
    exclude_lo: bool = False,
) -> Any:
    if key not in section:
        return default
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{path}.{key}: expected a number, got {value!r}")
    if integer and not isinstance(value, int):
        raise ConfigError(f"{path}.{key}: expected an integer, got {value!r}")
    in_range = (lo < value <= hi) if exclude_lo else (lo <= value <= hi)
    if not in_range:
        bracket = "(" if exclude_lo else "["
        raise ConfigError(f"{path}.{key}: must be in {bracket}{lo}, {hi}], got {value!r}")
    return int(value) if integer else float(value)


def _get_str(
    section: dict[str, Any],
    path: str,
    key: str,
    default: str,
    choices: tuple[str, ...] | None = None,
) -> str:
    if key not in section:
        return default
    value = section[key]
    if not isinstance(value, str):
        raise ConfigError(f"{path}.{key}: expected a string, got {value!r}")
    if choices is not None and value not in choices:
        raise ConfigError(f"{path}.{key}: must be one of {', '.join(choices)}, got {value!r}")
    return value


def _str_tuple(
    section: dict[str, Any],
    path: str,
    key: str,
    default: tuple[str, ...],
    choices: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    if key not in section:
        return default
    value = section[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{path}.{key}: expected a list of strings")
    if choices is not None:
        for item in value:
            if item not in choices and item != "all":
                raise ConfigError(f"{path}.{key}: unknown target {item!r}")
    return tuple(value)


def _parse_privacy(section: dict[str, Any]) -> PrivacyConfig:
    _check_keys(section, "privacy", {"consent", "collect_mouse", "collect_apps", "collect_health"})
    return PrivacyConfig(
        consent=_get_bool(section, "privacy", "consent", False),
        collect_mouse=_get_bool(section, "privacy", "collect_mouse", True),
        collect_apps=_get_bool(section, "privacy", "collect_apps", True),
        collect_health=_get_bool(section, "privacy", "collect_health", True),
    )


def _parse_render(section: dict[str, Any]) -> RenderConfig:
    _check_keys(
        section,
        "render",
        {
            "style",
            "mode",
            "width",
            "height",
            "seed",
            "output",
            "interval_minutes",
            "apply_wallpaper",
        },
    )
    return RenderConfig(
        style=_get_str(section, "render", "style", "slate", STYLES),
        mode=_get_str(section, "render", "mode", "dark", MODES),
        width=_get_num(section, "render", "width", 0, 0, 16384, integer=True),
        height=_get_num(section, "render", "height", 0, 0, 16384, integer=True),
        seed=_get_num(section, "render", "seed", 0, 0, 2**63 - 1, integer=True),
        output=_get_str(section, "render", "output", ""),
        interval_minutes=_get_num(section, "render", "interval_minutes", 60, 1, 1440),
        apply_wallpaper=_get_bool(section, "render", "apply_wallpaper", True),
    )


def _parse_safe_zones(section: dict[str, Any]) -> tuple[tuple[float, float, float, float], ...]:
    default: tuple[tuple[float, float, float, float], ...] = ((0.02, 0.04, 0.22, 0.60),)
    if "safe_zones" not in section:
        return default
    zones = section["safe_zones"]
    if not isinstance(zones, list) or len(zones) > MAX_SAFE_ZONES:
        raise ConfigError(f"effects.safe_zones: expected a list of at most {MAX_SAFE_ZONES} rects")
    result: list[tuple[float, float, float, float]] = []
    for index, rect in enumerate(zones):
        label = f"effects.safe_zones[{index}]"
        if not isinstance(rect, list) or len(rect) != 4:
            raise ConfigError(f"{label}: expected 4 numbers [x0, y0, x1, y1]")
        nums: list[float] = []
        for value in rect:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ConfigError(f"{label}: expected numbers in [0, 1]")
            if not 0.0 <= float(value) <= 1.0:
                raise ConfigError(f"{label}: values must be in [0, 1], got {value!r}")
            nums.append(float(value))
        x0, y0, x1, y1 = nums
        if not (x0 < x1 and y0 < y1):
            raise ConfigError(f"{label}: requires x0 < x1 and y0 < y1")
        result.append((x0, y0, x1, y1))
    return tuple(result)


def _parse_effects(section: dict[str, Any]) -> EffectsConfig:
    _check_keys(
        section,
        "effects",
        {
            "desire_paths",
            "coffee_rings",
            "click_pits",
            "dust",
            "moss",
            "kintsugi",
            "strength",
            "max_moss_coverage",
            "legibility_budget",
            "safe_zones",
        },
    )
    return EffectsConfig(
        desire_paths=_get_bool(section, "effects", "desire_paths", True),
        coffee_rings=_get_bool(section, "effects", "coffee_rings", True),
        click_pits=_get_bool(section, "effects", "click_pits", True),
        dust=_get_bool(section, "effects", "dust", True),
        moss=_get_bool(section, "effects", "moss", True),
        kintsugi=_get_bool(section, "effects", "kintsugi", True),
        strength=_get_num(section, "effects", "strength", 0.8, 0, 1),
        max_moss_coverage=_get_num(section, "effects", "max_moss_coverage", 0.35, 0, 1),
        legibility_budget=_get_num(section, "effects", "legibility_budget", 0.085, 0.01, 0.5),
        safe_zones=_parse_safe_zones(section),
    )


def _parse_model(section: dict[str, Any]) -> ModelConfig:
    _check_keys(
        section,
        "model",
        {
            "half_life_traffic_days",
            "half_life_dwell_days",
            "half_life_clicks_days",
            "maturity_hours",
            "idle_seconds",
            "dust_full_days",
        },
    )
    return ModelConfig(
        half_life_traffic_days=_get_num(
            section, "model", "half_life_traffic_days", 60, 0, 3650, exclude_lo=True
        ),
        half_life_dwell_days=_get_num(
            section, "model", "half_life_dwell_days", 45, 0, 3650, exclude_lo=True
        ),
        half_life_clicks_days=_get_num(
            section, "model", "half_life_clicks_days", 30, 0, 3650, exclude_lo=True
        ),
        maturity_hours=_get_num(section, "model", "maturity_hours", 40, 0, 100000, exclude_lo=True),
        idle_seconds=_get_num(section, "model", "idle_seconds", 60, 1, 3600),
        dust_full_days=_get_num(section, "model", "dust_full_days", 30, 1, 3650),
    )


def _parse_custom(section: dict[str, Any]) -> tuple[CustomStress, ...]:
    if "custom" not in section:
        return ()
    raw = section["custom"]
    if not isinstance(raw, list):
        raise ConfigError("stress.custom: expected a list of tables")
    result: list[CustomStress] = []
    for index, item in enumerate(raw):
        label = f"stress.custom[{index}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{label}: expected a table")
        _check_keys(item, label, {"name", "command", "max"})
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{label}.name: expected a non-empty string")
        command = item.get("command")
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(part, str) for part in command)
        ):
            raise ConfigError(f"{label}.command: expected a non-empty list of strings")
        maximum = item.get("max", 1.0)
        if isinstance(maximum, bool) or not isinstance(maximum, (int, float)) or maximum <= 0:
            raise ConfigError(f"{label}.max: expected a number > 0, got {maximum!r}")
        result.append(CustomStress(name=name, command=tuple(command), max=float(maximum)))
    return tuple(result)


def _parse_stress(section: dict[str, Any]) -> StressConfig:
    _check_keys(
        section,
        "stress",
        {
            "poll_minutes",
            "open_threshold",
            "close_threshold",
            "confirm_polls",
            "heal_days",
            "disk_enabled",
            "git_enabled",
            "git_repos",
            "git_dirty_days",
            "custom",
        },
    )
    open_threshold = _get_num(section, "stress", "open_threshold", 0.35, 0, 1)
    close_threshold = _get_num(section, "stress", "close_threshold", 0.15, 0, 1)
    if close_threshold > open_threshold:
        raise ConfigError("stress.close_threshold: must not exceed stress.open_threshold")
    return StressConfig(
        poll_minutes=_get_num(section, "stress", "poll_minutes", 5, 1, 1440),
        open_threshold=open_threshold,
        close_threshold=close_threshold,
        confirm_polls=_get_num(section, "stress", "confirm_polls", 2, 1, 20, integer=True),
        heal_days=_get_num(section, "stress", "heal_days", 3, 0, 365),
        disk_enabled=_get_bool(section, "stress", "disk_enabled", True),
        git_enabled=_get_bool(section, "stress", "git_enabled", False),
        git_repos=_str_tuple(section, "stress", "git_repos", ()),
        git_dirty_days=_get_num(section, "stress", "git_dirty_days", 3, 0, 365, exclude_lo=True),
        custom=_parse_custom(section),
    )


def _parse_palette(section: dict[str, Any]) -> PaletteConfig:
    _check_keys(
        section,
        "palette",
        {"enabled", "window_days", "half_life_days", "accent_chroma_floor"},
    )
    return PaletteConfig(
        enabled=_get_bool(section, "palette", "enabled", True),
        window_days=_get_num(section, "palette", "window_days", 14, 1, 3650, integer=True),
        half_life_days=_get_num(section, "palette", "half_life_days", 7, 0, 3650, exclude_lo=True),
        accent_chroma_floor=_get_num(section, "palette", "accent_chroma_floor", 0.09, 0, 0.3),
    )


def _parse_export(section: dict[str, Any]) -> ExportConfig:
    _check_keys(section, "export", {"dir", "targets"})
    return ExportConfig(
        dir=_get_str(section, "export", "dir", ""),
        targets=_str_tuple(
            section,
            "export",
            "targets",
            ("json", "css", "vscode", "terminal"),
            choices=EXPORT_TARGETS,
        ),
    )


def loads(text: str) -> Config:
    """Parse and validate TOML configuration text."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a table")
    _check_keys(
        raw,
        "root",
        {"schema_version", "privacy", "render", "effects", "model", "stress", "palette", "export"},
    )
    for name in ("privacy", "render", "effects", "model", "stress", "palette", "export"):
        if name in raw and not isinstance(raw[name], dict):
            raise ConfigError(f"{name}: expected a table")
    schema_version = raw.get("schema_version", 1)
    if isinstance(schema_version, bool) or schema_version != 1:
        raise ConfigError(f"schema_version: unsupported value {schema_version!r}")
    return Config(
        schema_version=1,
        privacy=_parse_privacy(raw.get("privacy", {})),
        render=_parse_render(raw.get("render", {})),
        effects=_parse_effects(raw.get("effects", {})),
        model=_parse_model(raw.get("model", {})),
        stress=_parse_stress(raw.get("stress", {})),
        palette=_parse_palette(raw.get("palette", {})),
        export=_parse_export(raw.get("export", {})),
    )


def load(path: Path | str | None = None) -> Config:
    """Load configuration from a file; missing files give defaults without consent."""
    target = Path(path) if path is not None else paths.config_path()
    if not target.exists():
        return Config()
    return loads(target.read_text(encoding="utf-8"))


def collectors_enabled(cfg: Config) -> bool:
    """Return True when the user has given consent for collection."""
    return bool(cfg.privacy.consent)
