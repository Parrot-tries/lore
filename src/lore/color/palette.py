"""Signature palette derived from app categories, with contrast guarantees."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from lore.clock import Clock, day_diff, shift_day
from lore.color.contrast import ensure_contrast
from lore.color.oklab import clamp_oklch_to_srgb, hex_to_rgb, rgb_to_hex
from lore.config import Config, PaletteConfig

if TYPE_CHECKING:
    from lore.store.repo import Repository

logger = logging.getLogger(__name__)

CATEGORY_HUES: dict[str, float] = {
    "code": 265.0,
    "terminal": 195.0,
    "browser": 235.0,
    "comms": 330.0,
    "media": 15.0,
    "design": 305.0,
    "office": 85.0,
    "games": 25.0,
    "system": 150.0,
    "other": 60.0,
}
DEFAULT_HUE = 250.0
DEFAULT_CHROMA = 0.09
MAX_HUE_MOVE_PER_DAY = 6.0
MIN_ELAPSED_DAYS = 1.0 / 24.0
MIN_SIGNAL_SECONDS = 600.0

FG_MIN = 7.0
FG_MUTED_MIN = 4.5
ACCENT_MIN = 3.0
ANSI_MIN = 4.5

ANSI_NAMES = (
    "black",
    "red",
    "green",
    "yellow",
    "blue",
    "magenta",
    "cyan",
    "white",
    "bright_black",
    "bright_red",
    "bright_green",
    "bright_yellow",
    "bright_blue",
    "bright_magenta",
    "bright_cyan",
    "bright_white",
)

_ANSI_SPEC: dict[str, tuple[float, float]] = {
    "black": (25.0, 0.0),
    "red": (25.0, 0.14),
    "green": (145.0, 0.13),
    "yellow": (90.0, 0.13),
    "blue": (260.0, 0.14),
    "magenta": (330.0, 0.14),
    "cyan": (200.0, 0.11),
    "white": (250.0, 0.01),
    "bright_black": (250.0, 0.02),
    "bright_red": (25.0, 0.15),
    "bright_green": (145.0, 0.14),
    "bright_yellow": (90.0, 0.14),
    "bright_blue": (260.0, 0.15),
    "bright_magenta": (330.0, 0.15),
    "bright_cyan": (200.0, 0.12),
    "bright_white": (250.0, 0.01),
}


@dataclass(frozen=True)
class Palette:
    """A full theme: named hex colors, 16 ANSI colors and metadata."""

    bg: str
    surface: str
    surface_alt: str
    border: str
    fg: str
    fg_muted: str
    accent: str
    accent2: str
    accent3: str
    danger: str
    warn: str
    ok: str
    info: str
    gold: str
    ansi: tuple[str, ...]
    mode: str
    hue: float
    as_of: str

    def rgb(self, name: str) -> np.ndarray:
        """Return a named color as an RGB array in [0, 1]."""
        return hex_to_rgb(str(getattr(self, name)))

    def as_dict(self) -> dict[str, object]:
        """Return the palette as a JSON-friendly dict."""
        return {
            "bg": self.bg,
            "surface": self.surface,
            "surface_alt": self.surface_alt,
            "border": self.border,
            "fg": self.fg,
            "fg_muted": self.fg_muted,
            "accent": self.accent,
            "accent2": self.accent2,
            "accent3": self.accent3,
            "danger": self.danger,
            "warn": self.warn,
            "ok": self.ok,
            "info": self.info,
            "gold": self.gold,
            "ansi": list(self.ansi),
        }


def _to_hex(lightness: float, chroma: float, hue: float) -> str:
    rgb = np.clip(np.asarray(clamp_oklch_to_srgb(lightness, chroma, hue)).reshape(3), 0.0, 1.0)
    return rgb_to_hex(rgb)


def _shortest_arc(delta: float) -> float:
    return (delta + 180.0) % 360.0 - 180.0


def tint_hue(hue: float, toward: float, amount: float) -> float:
    """Move a hue toward another hue along the shortest arc."""
    return (hue + amount * _shortest_arc(toward - hue)) % 360.0


def signature_hue(
    app_seconds: dict[str, dict[str, float]], as_of: str, cfg: PaletteConfig
) -> tuple[float, float]:
    """Return (hue, concentration) from decayed app-category seconds."""
    weighted: dict[str, float] = {}
    for day, categories in app_seconds.items():
        if day > as_of:
            continue
        age = day_diff(day, as_of)
        if age < 0 or age > cfg.window_days:
            continue
        day_weight = 0.5 ** (age / cfg.half_life_days)
        for category, seconds in categories.items():
            weighted[category] = weighted.get(category, 0.0) + float(seconds) * day_weight
    total = sum(weighted.values())
    if total < MIN_SIGNAL_SECONDS:
        return DEFAULT_HUE, 0.0
    x = 0.0
    y = 0.0
    for category, weight in weighted.items():
        hue = CATEGORY_HUES.get(category, CATEGORY_HUES["other"])
        share = weight / total
        x += share * math.cos(math.radians(hue))
        y += share * math.sin(math.radians(hue))
    hue_value = math.degrees(math.atan2(y, x)) % 360.0
    concentration = float(min(math.hypot(x, y), 1.0))
    return hue_value, concentration


def smooth_hue(stored: float, target: float, elapsed_days: float) -> float:
    """Move a stored hue toward target by at most 6 degrees per day."""
    days = max(elapsed_days, MIN_ELAPSED_DAYS)
    limit = MAX_HUE_MOVE_PER_DAY * days
    delta = _shortest_arc(target - stored)
    move = max(-limit, min(limit, delta))
    return (stored + move) % 360.0


def build_ansi(mode: str, hue: float, bg_rgb: np.ndarray) -> tuple[str, ...]:
    """Build 16 ANSI colors with WCAG contrast against bg where not exempt."""
    colors: list[str] = []
    dark = mode == "dark"
    for name in ANSI_NAMES:
        base_hue, chroma = _ANSI_SPEC[name]
        tinted = tint_hue(base_hue, hue, 0.15) if chroma > 0.05 else base_hue
        is_bright = name.startswith("bright_")
        if not dark:
            lightness = 0.52 if not is_bright else 0.44
        else:
            lightness = 0.66 if not is_bright else 0.76
        if name in ("black", "bright_black"):
            lightness = 0.14 if dark else 0.30
            if not dark and name == "black":
                lightness = 0.22
        if name in ("white", "bright_white"):
            lightness = 0.90 if dark else 0.72
        if name == "yellow" or name == "bright_yellow":
            chroma = min(chroma, 0.12)
        rgb = np.clip(
            np.asarray(clamp_oklch_to_srgb(lightness, chroma, tinted)).reshape(3), 0.0, 1.0
        )
        exempt = (dark and name in ("black", "bright_black")) or (not dark and name in ("white",))
        if not exempt:
            rgb = np.asarray(ensure_contrast(rgb, bg_rgb, ANSI_MIN)).reshape(3)
        colors.append(rgb_to_hex(rgb))
    return tuple(colors)


def palette_from_hue(hue: float, mode: str, chroma: float, as_of: str = "") -> Palette:
    """Build a complete palette from a signature hue, mode and accent chroma."""
    dark = mode == "dark"
    anchor = hue % 360.0
    accent_chroma = float(np.clip(chroma, 0.0, 0.25))
    if dark:
        bg = _to_hex(0.20, 0.015, anchor)
        surface = _to_hex(0.24, 0.018, anchor)
        surface_alt = _to_hex(0.28, 0.020, anchor)
        border = _to_hex(0.36, 0.025, anchor)
        fg = _to_hex(0.93, 0.012, anchor)
        fg_muted = _to_hex(0.72, 0.020, anchor)
        accent = _to_hex(0.74, accent_chroma, anchor)
        gold_l, gold_c, gold_h = 0.80, 0.14, 85.0
    else:
        bg = _to_hex(0.965, 0.008, anchor)
        surface = _to_hex(0.94, 0.010, anchor)
        surface_alt = _to_hex(0.91, 0.012, anchor)
        border = _to_hex(0.82, 0.020, anchor)
        fg = _to_hex(0.22, 0.012, anchor)
        fg_muted = _to_hex(0.42, 0.020, anchor)
        accent = _to_hex(0.52, accent_chroma, anchor)
        gold_l, gold_c, gold_h = 0.70, 0.14, 80.0

    bg_rgb = hex_to_rgb(bg)
    fg_rgb = np.asarray(ensure_contrast(hex_to_rgb(fg), bg_rgb, FG_MIN)).reshape(3)
    fg_muted_rgb = np.asarray(ensure_contrast(hex_to_rgb(fg_muted), bg_rgb, FG_MUTED_MIN)).reshape(
        3
    )
    accent_rgb = np.asarray(ensure_contrast(hex_to_rgb(accent), bg_rgb, ACCENT_MIN)).reshape(3)
    accent2 = _to_hex(0.74 if dark else 0.52, accent_chroma, anchor + 150.0)
    accent3 = _to_hex(0.74 if dark else 0.52, accent_chroma, anchor - 120.0)
    accent2_rgb = np.asarray(ensure_contrast(hex_to_rgb(accent2), bg_rgb, ACCENT_MIN)).reshape(3)
    accent3_rgb = np.asarray(ensure_contrast(hex_to_rgb(accent3), bg_rgb, ACCENT_MIN)).reshape(3)
    danger = _to_hex(0.62 if dark else 0.50, 0.17, tint_hue(25.0, anchor, 0.15))
    warn = _to_hex(0.78 if dark else 0.50, 0.14, tint_hue(85.0, anchor, 0.15))
    ok = _to_hex(0.70 if dark else 0.48, 0.14, tint_hue(145.0, anchor, 0.15))
    info = _to_hex(0.72 if dark else 0.48, 0.12, tint_hue(235.0, anchor, 0.15))
    gold = _to_hex(gold_l, gold_c, gold_h)
    ansi = build_ansi(mode, anchor, bg_rgb)
    return Palette(
        bg=bg,
        surface=surface,
        surface_alt=surface_alt,
        border=border,
        fg=rgb_to_hex(fg_rgb),
        fg_muted=rgb_to_hex(fg_muted_rgb),
        accent=rgb_to_hex(accent_rgb),
        accent2=rgb_to_hex(accent2_rgb),
        accent3=rgb_to_hex(accent3_rgb),
        danger=danger,
        warn=warn,
        ok=ok,
        info=info,
        gold=gold,
        ansi=ansi,
        mode=mode,
        hue=anchor,
        as_of=as_of,
    )


def compute_palette_for_day(
    app_seconds: dict[str, dict[str, float]], as_of: str, cfg: Config
) -> Palette:
    """Return the unsmoothed palette for a day (used by demos and timelapses)."""
    hue, concentration = signature_hue(app_seconds, as_of, cfg.palette)
    chroma = cfg.palette.accent_chroma_floor + 0.06 * concentration
    return palette_from_hue(hue, cfg.render.mode, chroma, as_of=as_of)


def resolve_palette(repo: Repository, clock: Clock, cfg: Config) -> Palette:
    """Compute the palette from the repository, smoothing and persisting its hue."""
    as_of = clock.today()
    if not cfg.palette.enabled:
        return palette_from_hue(
            DEFAULT_HUE, cfg.render.mode, cfg.palette.accent_chroma_floor, as_of=as_of
        )
    since = shift_day(as_of, -cfg.palette.window_days)
    apps = repo.get_app_seconds(since, as_of)
    target_hue, concentration = signature_hue(apps, as_of, cfg.palette)
    now = float(clock.now())
    stored_hue_raw = repo.get_meta("palette_hue")
    stored_ts_raw = repo.get_meta("palette_hue_ts")
    if stored_hue_raw is None:
        hue = target_hue
    else:
        stored_hue = float(stored_hue_raw)
        elapsed = MIN_ELAPSED_DAYS
        if stored_ts_raw is not None:
            elapsed = max((now - float(stored_ts_raw)) / 86400.0, MIN_ELAPSED_DAYS)
        hue = smooth_hue(stored_hue, target_hue, elapsed)
    if (
        stored_hue_raw is None
        or stored_ts_raw is None
        or abs(hue - float(stored_hue_raw)) > 1e-9
        or (stored_ts_raw is not None and now - float(stored_ts_raw) >= 3600.0)
    ):
        repo.set_meta("palette_hue", f"{hue:.4f}")
        repo.set_meta("palette_hue_ts", f"{now:.0f}")
    chroma = cfg.palette.accent_chroma_floor + 0.06 * concentration
    return palette_from_hue(hue, cfg.render.mode, chroma, as_of=as_of)
