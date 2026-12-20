"""Render determinism, seed sensitivity and PNG metadata hygiene."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from lore import __version__
from lore.model.grids import GRID_H, GRID_W
from lore.model.stress import StressEvent
from lore.model.wear import WearState
from lore.render.compose import EffectFlags, RenderRequest, render_wallpaper, save_png
from lore.render.kintsugi import generate_geometry

DAY = 86400.0
START = 1_700_000_000


def _wear() -> WearState:
    traffic = np.zeros((GRID_H, GRID_W), dtype=np.float32)
    traffic[60:90, 20:230] = 0.6
    dwell = np.zeros_like(traffic)
    dwell[30:40, 30:40] = 0.5
    clicks = np.zeros_like(traffic)
    clicks[70:80, 100:110] = 0.7
    return WearState(traffic=traffic, dwell=dwell, clicks=clicks, maturity=1.0, as_of="2024-01-01")


def _events() -> list[StressEvent]:
    healed = StressEvent(
        id=1,
        key="disk",
        kind="disk",
        severity=0.8,
        opened_at=START - int(5 * DAY),
        healed_at=START - int(4 * DAY),
        seed=7,
        geometry=generate_geometry(7, 1, 0.8),
    )
    recent = StressEvent(
        id=2,
        key="disk",
        kind="disk",
        severity=0.7,
        opened_at=START - 100,
        healed_at=START - 50,
        seed=7,
        geometry=generate_geometry(7, 2, 0.7),
    )
    return [healed, recent]


def _req(make_req, **overrides) -> RenderRequest:
    base = {
        "flags": EffectFlags(),
        "strength": 0.9,
        "neglect": 0.6,
        "dust_level": 0.4,
        "as_of_ts": START,
        "safe_zones": ((0.02, 0.04, 0.22, 0.60),),
    }
    base.update(overrides)
    return make_req(240, 135, **base)


def test_same_request_renders_identical_pixels(make_req, palette) -> None:
    wear = _wear()
    events = _events()
    first = np.asarray(render_wallpaper(_req(make_req), wear, palette, events))
    second = np.asarray(render_wallpaper(_req(make_req), wear, palette, events))
    assert np.array_equal(first, second)


def test_saved_png_bytes_are_identical_and_carry_metadata(
    make_req, palette, tmp_path: Path
) -> None:
    wear = _wear()
    events = _events()
    img = render_wallpaper(_req(make_req), wear, palette, events)
    path_a = save_png(img, tmp_path / "a.png", seed=7, as_of="2024-01-01")
    path_b = save_png(img, tmp_path / "b.png", seed=7, as_of="2024-01-01")
    assert path_a.read_bytes() == path_b.read_bytes()
    with Image.open(path_a) as loaded:
        assert loaded.format == "PNG"
        assert loaded.mode == "RGB"
        assert loaded.size == (240, 135)
        text = loaded.info
    assert text["lore:version"] == __version__
    assert text["lore:seed"] == "7"
    assert text["lore:as_of"] == "2024-01-01"
    assert {k for k in text if k.startswith("lore:")} == {
        "lore:version",
        "lore:seed",
        "lore:as_of",
    }
    for value in (text["lore:version"], text["lore:seed"], text["lore:as_of"]):
        assert str(tmp_path) not in str(value)
        assert "/" not in str(value) and "\\" not in str(value)


def test_save_png_is_atomic_and_creates_parents(tmp_path: Path, palette) -> None:
    img = Image.new("RGB", (16, 16), (10, 20, 30))
    target = tmp_path / "nested" / "deep" / "wall.png"
    out = save_png(img, target, seed=0, as_of="2024-01-01")
    assert out == target
    assert target.exists()
    leftovers = list(target.parent.iterdir())
    assert [p.name for p in leftovers] == ["wall.png"]


def test_different_seed_gives_different_pixels(make_req, palette) -> None:
    wear = _wear()
    events = _events()
    first = np.asarray(render_wallpaper(_req(make_req, seed=1), wear, palette, events))
    second = np.asarray(render_wallpaper(_req(make_req, seed=2), wear, palette, events))
    assert not np.array_equal(first, second)


def test_time_advances_healing(make_req, palette) -> None:
    wear = _wear()
    events = _events()
    gold = lambda arr: int(  # noqa: E731
        (
            (arr[..., 0] > 90) & (arr[..., 0].astype(int) - arr[..., 2] > 25) & (arr[..., 1] > 70)
        ).sum()
    )
    early = np.asarray(render_wallpaper(_req(make_req, as_of_ts=START - 60), wear, palette, events))
    late = np.asarray(
        render_wallpaper(_req(make_req, as_of_ts=START + int(5 * DAY)), wear, palette, events)
    )
    assert gold(late) > gold(early)
    assert not np.array_equal(early, late)


def test_fast_mode_halves_the_work(make_req, palette) -> None:
    wear = _wear()
    events = _events()
    full = render_wallpaper(_req(make_req), wear, palette, events)
    fast = render_wallpaper(_req(make_req, fast=True), wear, palette, events)
    assert fast.size == full.size
    assert not np.array_equal(np.asarray(fast), np.asarray(full))


def test_render_rejects_tiny_size(make_req, palette) -> None:
    import pytest

    with pytest.raises(ValueError):
        render_wallpaper(make_req(4, 4), WearState.pristine("2024-01-01"), palette, [])
