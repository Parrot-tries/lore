"""Shared fixtures. Every test is isolated under a temporary LORE_HOME."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from lore.clock import FakeClock
from lore.color.palette import Palette, palette_from_hue
from lore.config import Config
from lore.render.compose import EffectFlags, RenderRequest
from lore.store.repo import Repository

FIXED_TS = 1_700_000_000.0  # 2023-11-14 22:13:20 UTC


@pytest.fixture(autouse=True)
def lore_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point LORE_HOME at a fresh temporary directory for every test."""
    home = tmp_path / "lore-home"
    home.mkdir()
    monkeypatch.setenv("LORE_HOME", str(home))
    return home


@pytest.fixture
def clock() -> FakeClock:
    """A deterministic fake clock."""
    return FakeClock(FIXED_TS)


@pytest.fixture
def repo(tmp_path: Path, clock: FakeClock) -> Iterator[Repository]:
    """An empty repository backed by a temporary SQLite file."""
    repository = Repository(tmp_path / "lore.sqlite", clock=clock)
    yield repository
    repository.close()


@pytest.fixture
def cfg() -> Config:
    """The default configuration."""
    return Config()


@pytest.fixture
def palette() -> Palette:
    """A dark palette at the default hue."""
    return palette_from_hue(250.0, "dark", 0.09, as_of="2024-01-01")


@pytest.fixture
def make_req() -> Callable[..., RenderRequest]:
    """Factory for small RenderRequests with all effects off by default."""

    def _make(width: int = 160, height: int = 90, **overrides: Any) -> RenderRequest:
        data: dict[str, Any] = {
            "width": width,
            "height": height,
            "style": "slate",
            "mode": "dark",
            "seed": 7,
            "as_of_ts": int(FIXED_TS),
            "strength": 0.8,
            "flags": EffectFlags(
                desire_paths=False,
                coffee_rings=False,
                click_pits=False,
                dust=False,
                moss=False,
                kintsugi=False,
            ),
            "max_moss_coverage": 0.35,
            "legibility_budget": 0.085,
            "safe_zones": (),
            "dust_level": 0.0,
            "neglect": 0.0,
        }
        data.update(overrides)
        return RenderRequest(**data)

    return _make
