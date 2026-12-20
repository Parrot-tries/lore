"""Generate README assets deterministically from `demo --seed 7 --persona coder`.

Run with `make assets` (or `python tools/make_assets.py`). All images are produced by the
project's own render pipeline; nothing is downloaded or hand-painted.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lore.cli import _make_demo, render_from_repo  # noqa: E402
from lore.clock import SystemClock, day_end_ts, shift_day  # noqa: E402
from lore.color.palette import resolve_palette  # noqa: E402
from lore.config import Config  # noqa: E402
from lore.render.timelapse import render_frames  # noqa: E402
from lore.store.repo import Repository  # noqa: E402

SEED = 7
PERSONA = "coder"
DAYS = 120

STILL_SIZE = (800, 450)
FRAME_SIZE = (480, 270)
GIF_SIZE = (320, 180)
GIF_FPS = 12.0
GIF_FALLBACK_FPS = 8.0
GIF_BUDGET = 1_700_000
TOTAL_BUDGET = 3 * 1024 * 1024
ASSETS = ROOT / "docs" / "assets"
STALE = ("hero.gif", "day0.png", "day30.png", "day120.png", "kintsugi.png", "palette.png")


def _save_png(img: Image.Image, path: Path) -> None:
    """Save an RGB PNG with optimize=True."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, format="PNG", optimize=True)


def _save_gif(frames: list[Image.Image], path: Path, fps: float, colors: int) -> int:
    """Save frames as a looping GIF with an adaptive palette; return the size in bytes."""
    palette_frames = [
        frame.resize(GIF_SIZE, Image.Resampling.LANCZOS).convert(
            "P", palette=Image.Palette.ADAPTIVE, colors=colors
        )
        for frame in frames
    ]
    duration_ms = max(1, int(round(1000.0 / max(0.1, fps))))
    first, *rest = palette_frames
    first.save(
        path,
        format="GIF",
        save_all=True,
        append_images=rest,
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    return path.stat().st_size


def _build_hero_gif(frames: list[Image.Image], path: Path) -> int:
    """Write the hero GIF, reducing frames/colors if it exceeds its budget."""
    size = _save_gif(frames, path, GIF_FPS, 128)
    if size <= GIF_BUDGET:
        return size
    reduced = frames[::2]
    if reduced[-1] is not frames[-1]:
        reduced.append(frames[-1])
    size = _save_gif(reduced, path, GIF_FALLBACK_FPS, 96)
    if size <= GIF_BUDGET:
        return size
    return _save_gif(reduced[::2], path, GIF_FALLBACK_FPS, 64)


def _kintsugi_crop(repo: Repository, day_render: np.ndarray, as_of: str) -> Image.Image:
    """Crop the most recent healed crack at 2x zoom from the full-size day render."""
    healed = [
        event
        for event in repo.all_events(until_ts=int(day_end_ts(as_of)))
        if event.healed_at is not None
    ]
    height, width = day_render.shape[:2]
    cx, cy = width / 2.0, height / 2.0
    if healed:
        event = max(healed, key=lambda e: (e.healed_at or 0, e.severity))
        points = [pt for branch in event.geometry.get("branches") or [] for pt in branch["points"]]
        if points:
            cx = float(np.mean([p[0] for p in points])) * width
            cy = float(np.mean([p[1] for p in points])) * height
    full = Image.fromarray(day_render.astype(np.uint8), "RGB")
    crop_w, crop_h = 320, 180
    left = int(np.clip(cx - crop_w / 2, 0, full.width - crop_w))
    top = int(np.clip(cy - crop_h / 2, 0, full.height - crop_h))
    crop = full.crop((left, top, left + crop_w, top + crop_h))
    return crop.resize((crop_w * 2, crop_h * 2), Image.Resampling.LANCZOS)


def _palette_strip(
    hexes: list[str], labels: list[str], bg: str, fg: str, fg_muted: str, path: Path
) -> None:
    """Draw a labelled swatch strip with Pillow's default font."""
    width, height = 800, 220
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    margin = 24
    columns = len(hexes)
    gap = 8
    swatch_w = (width - 2 * margin - gap * (columns - 1)) // columns
    swatch_h = 120
    top = 44
    for index, (color, label) in enumerate(zip(hexes, labels, strict=True)):
        x = margin + index * (swatch_w + gap)
        draw.rectangle([x, top, x + swatch_w, top + swatch_h], fill=color)
        draw.text((x, top + swatch_h + 8), label, fill=fg_muted)
        draw.text((x, height - 26), color, fill=fg_muted)
    draw.text((margin, 16), "Lore signature palette - demo seed 7 (coder)", fill=fg)
    _save_png(img, path)


def main() -> int:
    """Build every README asset and enforce the size budgets."""
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name in STALE:
        target = ASSETS / name
        if target.exists():
            target.unlink()

    as_of = SystemClock().today()
    first_day = shift_day(as_of, -(DAYS - 1))
    day0 = first_day
    day30 = shift_day(first_day, 30)
    day120 = as_of

    with tempfile.TemporaryDirectory() as tmp:
        _, repo, clock = _make_demo(Path(tmp) / "demo", DAYS, SEED, PERSONA)
        try:
            cfg = Config()
            stills: dict[str, np.ndarray] = {}
            for name, day in (("day0.png", day0), ("day30.png", day30), ("day120.png", day120)):
                path = render_from_repo(
                    cfg,
                    repo,
                    clock,
                    out=ASSETS / name,
                    as_of=day,
                    seed=SEED,
                    width=STILL_SIZE[0],
                    height=STILL_SIZE[1],
                )
                with Image.open(path) as img:
                    stills[name] = np.asarray(img.convert("RGB"))
            crop = _kintsugi_crop(repo, stills["day120.png"], day120)
            _save_png(crop, ASSETS / "kintsugi.png")
            palette = resolve_palette(repo, clock, cfg)
            hexes = [
                palette.bg,
                palette.surface,
                palette.surface_alt,
                palette.border,
                palette.accent,
                palette.accent2,
                palette.gold,
                palette.danger,
                palette.ok,
            ]
            labels = [
                "bg",
                "surface",
                "surface_alt",
                "border",
                "accent",
                "accent2",
                "gold",
                "danger",
                "ok",
            ]
            _palette_strip(
                hexes, labels, palette.bg, palette.fg, palette.fg_muted, ASSETS / "palette.png"
            )
            frames = render_frames(
                repo, clock, cfg, days=DAYS, size=FRAME_SIZE, seed=SEED, fast=True
            )
            _build_hero_gif(frames, ASSETS / "hero.gif")
        finally:
            repo.close()

    files = sorted(p for p in ASSETS.iterdir() if p.is_file())
    total = sum(p.stat().st_size for p in files)
    for path in files:
        print(f"{path.relative_to(ROOT).as_posix():32s} {path.stat().st_size / 1024:8.1f} KB")
    print(f"total: {total / 1024:.1f} KB ({total / (1024 * 1024):.2f} MB)")
    if total > TOTAL_BUDGET:
        print("ERROR: docs/assets exceeds 3 MB", file=sys.stderr)
        return 1
    with Image.open(ASSETS / "hero.gif") as gif:
        print(f"hero.gif frames: {gif.n_frames}, size: {gif.size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
