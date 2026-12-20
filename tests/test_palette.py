"""Signature palette: contrast guarantees, hue math and smoothing."""

from __future__ import annotations

import re

import numpy as np
import pytest

from lore.clock import FakeClock, shift_day
from lore.color.contrast import contrast_ratio
from lore.color.oklab import hex_to_rgb
from lore.color.palette import (
    ANSI_NAMES,
    CATEGORY_HUES,
    DEFAULT_HUE,
    build_ansi,
    compute_palette_for_day,
    palette_from_hue,
    resolve_palette,
    signature_hue,
    smooth_hue,
    tint_hue,
)
from lore.config import Config, PaletteConfig
from lore.store.repo import Repository

HEX_RE = re.compile(r"^#[0-9a-f]{6}$")
MODES = ("dark", "light")


def _check_hex(value: str) -> None:
    assert HEX_RE.match(value), value


def test_palette_fields_are_valid_hex(palette) -> None:
    for field in (
        "bg",
        "surface",
        "surface_alt",
        "border",
        "fg",
        "fg_muted",
        "accent",
        "accent2",
        "accent3",
        "danger",
        "warn",
        "ok",
        "info",
        "gold",
    ):
        _check_hex(getattr(palette, field))
    assert len(palette.ansi) == 16
    for value in palette.ansi:
        _check_hex(value)
    payload = palette.as_dict()
    assert payload["bg"] == palette.bg
    assert len(payload["ansi"]) == 16  # type: ignore[arg-type]


@pytest.mark.parametrize("mode", MODES)
def test_contrast_guarantees_for_200_random_hues(mode: str) -> None:
    rng = np.random.default_rng(1234 if mode == "dark" else 4321)
    exempt = {"black", "bright_black"} if mode == "dark" else {"white"}
    for hue in rng.uniform(0.0, 360.0, size=200):
        palette = palette_from_hue(float(hue), mode, 0.11)
        bg = hex_to_rgb(palette.bg)
        assert contrast_ratio(hex_to_rgb(palette.fg), bg) >= 7.0
        assert contrast_ratio(hex_to_rgb(palette.fg_muted), bg) >= 4.5
        assert contrast_ratio(hex_to_rgb(palette.accent), bg) >= 3.0
        assert contrast_ratio(hex_to_rgb(palette.accent2), bg) >= 3.0
        assert contrast_ratio(hex_to_rgb(palette.accent3), bg) >= 3.0
        for name, color in zip(ANSI_NAMES, palette.ansi, strict=True):
            if name in exempt:
                continue
            assert contrast_ratio(hex_to_rgb(color), bg) >= 4.5, (mode, hue, name)


def test_ansi_exempt_names_are_documented_and_dimmable(mode: str = "dark") -> None:
    palette = palette_from_hue(250.0, mode, 0.09)
    bg = hex_to_rgb(palette.bg)
    assert contrast_ratio(hex_to_rgb(palette.ansi[0]), bg) < 4.5 or mode != "dark"
    ansi_dark = build_ansi("dark", 250.0, bg)
    assert len(ansi_dark) == 16
    light_palette = palette_from_hue(250.0, "light", 0.09)
    light_bg = hex_to_rgb(light_palette.bg)
    assert contrast_ratio(hex_to_rgb(light_palette.ansi[7]), light_bg) < 4.5


def test_accent_hues_are_relative_to_signature() -> None:
    palette = palette_from_hue(200.0, "dark", 0.12)
    assert palette.accent2 != palette.bg
    assert palette.danger != palette.warn
    other = palette_from_hue(200.0, "dark", 0.12)
    assert palette == other


def test_signature_hue_defaults_without_data() -> None:
    hue, concentration = signature_hue({}, "2024-05-01", PaletteConfig())
    assert hue == DEFAULT_HUE
    assert concentration == 0.0
    small = {"2024-05-01": {"code": 100.0}}
    hue2, concentration2 = signature_hue(small, "2024-05-01", PaletteConfig())
    assert hue2 == DEFAULT_HUE
    assert concentration2 == 0.0


def test_signature_hue_follows_dominant_category() -> None:
    apps = {"2024-05-01": {"code": 3600.0, "terminal": 100.0}}
    hue, concentration = signature_hue(apps, "2024-05-01", PaletteConfig())
    assert abs(hue - CATEGORY_HUES["code"]) < 12.0
    assert concentration > 0.9
    apps2 = {"2024-05-01": {"games": 2000.0}}
    hue2, concentration2 = signature_hue(apps2, "2024-05-01", PaletteConfig())
    assert abs(hue2 - CATEGORY_HUES["games"]) < 1.0
    assert abs(concentration2 - 1.0) < 1e-6


def test_signature_hue_ignores_old_days_and_future_days() -> None:
    apps = {
        "2024-04-01": {"code": 100000.0},
        "2024-05-01": {"games": 1000.0},
        "2024-06-01": {"design": 50000.0},
    }
    hue, _ = signature_hue(apps, "2024-05-01", PaletteConfig(window_days=14))
    assert abs(hue - CATEGORY_HUES["games"]) < 1.0


def test_smooth_hue_moves_at_most_six_degrees_per_day() -> None:
    assert smooth_hue(10.0, 100.0, 1.0) == 16.0
    assert smooth_hue(10.0, 100.0, 0.5) == 13.0
    assert smooth_hue(10.0, 15.0, 1.0) == 15.0
    assert smooth_hue(1.0, 5.0, 0.0) == pytest.approx(1.0 + 6.0 / 24.0, abs=1e-6)
    wrapped = smooth_hue(358.0, 2.0, 1.0)
    assert 0.0 <= wrapped < 5.0
    assert tint_hue(350.0, 10.0, 0.5) == pytest.approx(0.0, abs=1e-6)


def test_compute_palette_for_day(clock: FakeClock) -> None:
    cfg = Config()
    today = clock.today()
    palette = compute_palette_for_day({today: {"design": 5000.0}}, today, cfg)
    assert abs(palette.hue - CATEGORY_HUES["design"]) < 5.0
    assert palette.as_of == today
    assert palette.mode == "dark"


def test_resolve_palette_first_call_and_persistence(clock: FakeClock, tmp_path) -> None:
    repo = Repository(tmp_path / "p.sqlite", clock=clock)
    try:
        cfg = Config()
        today = clock.today()
        empty = resolve_palette(repo, clock, cfg)
        assert empty.hue == pytest.approx(DEFAULT_HUE, abs=0.01)
        assert repo.get_meta("palette_hue") is not None

        repo.add_app_seconds(today, "games", 3600.0)
        first = resolve_palette(repo, clock, cfg)
        assert abs(first.hue - DEFAULT_HUE) <= 6.0 / 24.0 + 0.01

        clock.advance(86400.0)
        second = resolve_palette(repo, clock, cfg)
        delta = abs((second.hue - first.hue + 180.0) % 360.0 - 180.0)
        assert delta <= 6.0 + 0.01

        for _ in range(40):
            clock.advance(86400.0)
            repo.add_app_seconds(clock.today(), "games", 3600.0)
            second = resolve_palette(repo, clock, cfg)
        assert abs(second.hue - CATEGORY_HUES["games"]) < 15.0
    finally:
        repo.close()


def test_resolve_palette_disabled_returns_default(clock: FakeClock, tmp_path) -> None:
    repo = Repository(tmp_path / "p2.sqlite", clock=clock)
    try:
        cfg = Config(palette=PaletteConfig(enabled=False))
        palette = resolve_palette(repo, clock, cfg)
        assert palette.hue == DEFAULT_HUE
        assert repo.get_meta("palette_hue") is None
    finally:
        repo.close()


def test_shift_day_helper_matches_window() -> None:
    assert shift_day("2024-03-01", -14) == "2024-02-16"
