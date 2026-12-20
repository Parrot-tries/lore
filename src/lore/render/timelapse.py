"""Timelapse: render the aging process into an animated GIF."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from lore import paths
from lore.clock import Clock, day_end_ts, parse_day, shift_day
from lore.color.palette import compute_palette_for_day
from lore.config import Config
from lore.model.neglect import dust_level
from lore.model.wear import compute_wear
from lore.render.compose import RenderRequest, render_wallpaper

logger = logging.getLogger(__name__)

MAX_FRAMES = 90
FALLBACK_FRAMES = 60
GIF_BUDGET_BYTES = 4 * 1024 * 1024


def frame_dates(as_of: str, days: int, max_frames: int = MAX_FRAMES) -> list[str]:
    """Return evenly spaced ISO dates ending at as_of."""
    total_days = max(1, int(days))
    frames = min(total_days, max_frames)
    if frames == 1:
        return [as_of]
    offsets = sorted({int(round(i * (total_days - 1) / (frames - 1))) for i in range(frames)})
    return [shift_day(as_of, -offset) for offset in sorted(offsets, reverse=True)]


def _neglect_at(repo: Any, day_ts: int) -> float:
    return float(repo.neglect_index_as_of(day_ts, 0.0))


def _dust_at(repo: Any, today: str, day_ts: int, dust_full_days: float) -> float:
    wiped = repo.last_ritual("wipe", until_ts=day_ts)
    if wiped is not None:
        days_since = max((day_ts - int(wiped)) / 86400.0, 0.0)
    else:
        days = repo.list_days()
        if days:
            first = parse_day(min(days))
            current = parse_day(shift_day(today, 0))
            days_since = float(max((current - first).days, 0))
        else:
            days_since = 0.0
    return dust_level(min(days_since, 60.0), dust_full_days)


def _label_frame(img: Image.Image, text: str, fg: str) -> Image.Image:
    draw = ImageDraw.Draw(img)
    width, height = img.size
    bbox = draw.textbbox((0, 0), text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    margin = max(6, int(height * 0.02))
    draw.text((width - tw - margin, height - th - margin), text, fill=fg)
    return img


def render_frames(
    repo: Any,
    clock: Clock,
    cfg: Config,
    *,
    days: int = 90,
    size: tuple[int, int] = (640, 360),
    seed: int | None = None,
    fast: bool = True,
    label: bool = True,
) -> list[Image.Image]:
    """Render one labelled frame per sampled date."""
    as_of = clock.today()
    dates = frame_dates(as_of, days)
    render_seed = int(cfg.render.seed if seed is None else seed)
    if render_seed == 0:
        render_seed = _install_seed(repo)
    frames: list[Image.Image] = []
    total = len(dates)
    for index, day in enumerate(dates):
        day_ts = day_end_ts(day, 0.0)
        wear = compute_wear(repo, day, cfg.model)
        since = shift_day(day, -cfg.palette.window_days)
        apps = repo.get_app_seconds(since, day)
        palette = compute_palette_for_day(apps, day, cfg)
        neglect = _neglect_at(repo, day_ts)
        dust = _dust_at(repo, as_of, day_ts, cfg.model.dust_full_days)
        events = repo.all_events(until_ts=day_ts)
        request = RenderRequest.from_config(
            cfg,
            width=size[0],
            height=size[1],
            seed=render_seed,
            as_of_ts=day_ts,
            dust_level=dust,
            neglect=neglect,
            fast=fast,
        )
        img = render_wallpaper(request, wear, palette, events)
        if label:
            img = _label_frame(img.copy(), f"Day {index + 1} / {total}", palette.fg_muted)
        frames.append(img)
    return frames


def _install_seed(repo: Any) -> int:
    stored = repo.get_meta("install_id")
    if stored:
        try:
            return int(str(stored))
        except ValueError:
            return 1
    return 7


def _save_gif(frames: list[Image.Image], out: Path, duration_ms: int) -> int:
    first, *rest = frames
    first.save(
        out,
        format="GIF",
        save_all=True,
        append_images=rest,
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    return out.stat().st_size


def _quantize(frames: list[Image.Image], colors: int) -> list[Image.Image]:
    out: list[Image.Image] = []
    for frame in frames:
        pal = frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=colors)
        out.append(pal)
    return out


def render_timelapse(
    repo: Any,
    clock: Clock,
    cfg: Config,
    *,
    days: int = 90,
    fps: float = 10.0,
    size: tuple[int, int] = (640, 360),
    out: Path | str | None = None,
    seed: int | None = None,
    fast: bool = True,
) -> Path:
    """Render the aging GIF and return its path (<= 4 MB when possible)."""
    target = Path(out) if out is not None else paths.cache_dir() / "timelapse.gif"
    target.parent.mkdir(parents=True, exist_ok=True)
    duration_ms = max(1, int(round(1000.0 / max(0.1, float(fps)))))
    frames = render_frames(repo, clock, cfg, days=days, size=size, seed=seed, fast=fast)
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "frames.gif"
        size_bytes = _save_gif(frames, candidate, duration_ms)
        if size_bytes > GIF_BUDGET_BYTES:
            logger.info("timelapse GIF is %.1f MB, reducing colors", size_bytes / 1e6)
            size_bytes = _save_gif(_quantize(frames, 128), candidate, duration_ms)
        if size_bytes > GIF_BUDGET_BYTES and len(frames) > FALLBACK_FRAMES:
            logger.info("timelapse GIF still too large, reducing frames")
            step = max(1, len(frames) // FALLBACK_FRAMES)
            reduced = frames[::step]
            if reduced[-1] is not frames[-1]:
                reduced.append(frames[-1])
            size_bytes = _save_gif(_quantize(reduced, 128), candidate, duration_ms)
        target.write_bytes(candidate.read_bytes())
    return target


__all__ = ["frame_dates", "render_frames", "render_timelapse"]
