"""Timelapse frame sampling and GIF output."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from lore.config import Config
from lore.demo.simulate import make_demo_clock, simulate
from lore.render import timelapse
from lore.render.timelapse import frame_dates, render_frames, render_timelapse
from lore.store.repo import Repository

AS_OF = "2024-06-01"


def _demo_repo(tmp_path: Path, days: int = 12) -> tuple[Repository, object]:
    clock = make_demo_clock(AS_OF)
    repo = Repository(tmp_path / "t.sqlite", clock=clock)
    simulate(repo, clock, days, 7, "coder")
    return repo, clock


def test_frame_dates_one_day_and_many() -> None:
    assert frame_dates(AS_OF, 1) == [AS_OF]
    dates = frame_dates(AS_OF, 90)
    assert len(dates) == 90
    assert dates[-1] == AS_OF
    assert dates == sorted(set(dates))
    assert dates[0] == "2024-03-04"
    assert len(frame_dates(AS_OF, 200)) == timelapse.MAX_FRAMES
    assert len(frame_dates(AS_OF, 30)) == 30
    assert frame_dates(AS_OF, 30)[-1] == AS_OF


def test_render_frames_shape_and_labels(tmp_path: Path) -> None:
    repo, clock = _demo_repo(tmp_path, 6)
    try:
        cfg = Config()
        cfg = Config(render=type(cfg.render)(width=160, height=90, seed=7))
        frames = render_frames(repo, clock, cfg, days=6, size=(160, 90), fast=True, label=True)
        assert len(frames) == 6
        assert all(isinstance(frame, Image.Image) for frame in frames)
        assert all(frame.size == (160, 90) for frame in frames)
        plain = render_frames(repo, clock, cfg, days=6, size=(160, 90), fast=True, label=False)
        assert len(plain) == 6
        import numpy as np

        assert not np.array_equal(np.asarray(frames[0]), np.asarray(plain[0]))
    finally:
        repo.close()


def test_render_timelapse_gif(tmp_path: Path) -> None:
    repo, clock = _demo_repo(tmp_path, 8)
    try:
        cfg = Config()
        out = tmp_path / "out" / "lapse.gif"
        path = render_timelapse(
            repo, clock, cfg, days=8, fps=5.0, size=(160, 90), out=out, seed=7, fast=True
        )
        assert path == out
        assert out.exists()
        assert out.stat().st_size < 4 * 1024 * 1024
        with Image.open(out) as gif:
            assert gif.format == "GIF"
            assert gif.n_frames == 8
            assert gif.size == (160, 90)
            assert gif.info.get("duration", 0) > 0
    finally:
        repo.close()


def test_render_timelapse_reduces_colors_when_budget_is_tiny(tmp_path: Path, monkeypatch) -> None:
    repo, clock = _demo_repo(tmp_path, 3)
    try:
        monkeypatch.setattr(timelapse, "GIF_BUDGET_BYTES", 1)
        out = tmp_path / "tiny.gif"
        path = render_timelapse(
            repo, clock, Config(), days=3, fps=5.0, size=(128, 72), out=out, seed=7, fast=True
        )
        assert path.exists()
        with Image.open(path) as gif:
            assert gif.n_frames == 3
    finally:
        repo.close()
