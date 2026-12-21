"""Kintsugi: cracks from stress events, healed with gold over time."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw

from lore.color.palette import Palette
from lore.model.grids import gaussian_blur
from lore.model.stress import StressEvent, heal_progress
from lore.render.guard import zone_map
from lore.render.noise import smoothstep
from lore.rng import derive

if TYPE_CHECKING:
    from lore.render.compose import RenderRequest

GOLD_DARK = np.array([0.55, 0.38, 0.10], dtype=np.float32)
GOLD_LIGHT = np.array([0.98, 0.84, 0.45], dtype=np.float32)
GOLD_GLOW_RGB = np.array([0.95, 0.78, 0.40], dtype=np.float32)
GOLD_INIT = (139, 97, 26, 0)
LIGHT_DIR = (-0.5, -0.6, 0.62)
MAX_EVENTS = 24
HIGH_SEVERITY = 0.6
LOW_OPACITY = 0.4
MAX_BRANCHES = 10
BRANCH_DECAY = 0.4
CHILD_LENGTH_SCALE = 0.6
MAX_DEPTH = 3
SUPERSAMPLE = 3
LARGE_IMAGE_SUPERSAMPLE = 2
SMALL_IMAGE_HEIGHT = 720
LARGE_IMAGE_HEIGHT = 1400
CORE_COLOR = (0.05, 0.05, 0.05)


@dataclass(frozen=True)
class GoldPolyline:
    """A visible gold part of a branch with its global start distance (pixels)."""

    points: np.ndarray
    start_s: float
    depth: int


@dataclass(frozen=True)
class OpenPolyline:
    """A still-open part of a branch in pixel coordinates."""

    points: np.ndarray
    depth: int


def generate_geometry(seed: int, event_id: int, severity: float) -> dict[str, Any]:
    """Generate deterministic crack geometry for an event (normalized coordinates)."""
    rng = derive(seed, "crack", event_id)
    sev = float(np.clip(severity, 0.0, 1.0))
    aspect = 16.0 / 9.0
    diag = math.hypot(aspect, 1.0)
    edge = int(rng.integers(0, 4))
    pos = float(rng.uniform(0.1, 0.9))
    if edge == 0:
        start_x, start_y, heading = pos * aspect, 0.0, math.pi / 2.0
    elif edge == 1:
        start_x, start_y, heading = aspect, pos, math.pi
    elif edge == 2:
        start_x, start_y, heading = pos * aspect, 1.0, -math.pi / 2.0
    else:
        start_x, start_y, heading = 0.0, pos, 0.0
    start_angle = heading + float(rng.uniform(-0.5, 0.5))
    n_main = int(round(40 + 140 * sev))
    branch_prob = 0.06 + 0.06 * sev
    branches: list[dict[str, Any]] = []
    queue: deque[tuple[float, float, float, int, int]] = deque(
        [(start_x, start_y, start_angle, 0, n_main)]
    )
    total_len = 0.0
    while queue and len(branches) < MAX_BRANCHES:
        cx, cy, angle, depth, n_steps = queue.popleft()
        points = [[round(min(max(cx / aspect, 0.0), 1.0), 4), round(min(max(cy, 0.0), 1.0), 4)]]
        cur_angle = angle
        length_here = 0.0
        for _ in range(n_steps):
            step_len = (0.006 + 0.004 * float(rng.random())) * diag
            cur_angle = (
                cur_angle * 0.7 + float(rng.normal(0.0, 0.35)) * 0.3 + float(rng.normal(0.0, 0.12))
            )
            nx = cx + math.cos(cur_angle) * step_len
            ny = cy + math.sin(cur_angle) * step_len
            x_norm = nx / aspect
            if x_norm < 0.0 or x_norm > 1.0 or ny < 0.0 or ny > 1.0:
                break
            length_here += math.hypot(nx - cx, ny - cy) / diag
            cx, cy = nx, ny
            points.append([round(x_norm, 4), round(ny, 4)])
            can_branch = depth < MAX_DEPTH and len(queue) + len(branches) < MAX_BRANCHES
            step_branch_prob = branch_prob * (BRANCH_DECAY**depth)
            if can_branch and float(rng.random()) < step_branch_prob:
                side = 1.0 if float(rng.random()) < 0.5 else -1.0
                child_angle = cur_angle + side * float(rng.uniform(0.45, 1.0))
                child_steps = max(
                    3, int(round(n_main * (0.55 ** (depth + 1)) * CHILD_LENGTH_SCALE))
                )
                queue.append((cx, cy, child_angle, depth + 1, child_steps))
        if len(points) >= 2:
            branches.append({"points": points, "depth": depth})
            total_len += length_here
    return {"branches": branches, "length_total": round(total_len, 4)}


def partition_branches(
    geometry: dict[str, Any], width: int, height: int, progress: float
) -> tuple[list[GoldPolyline], list[OpenPolyline], float]:
    """Split polylines into gold (before the front) and open (after the front) parts."""
    branches = geometry.get("branches", []) if isinstance(geometry, dict) else []
    pixel_branches: list[tuple[np.ndarray, np.ndarray, int]] = []
    total = 0.0
    for branch in branches:
        pts = np.asarray(branch.get("points", []), dtype=np.float32).reshape(-1, 2)
        if pts.shape[0] < 2:
            continue
        pix = np.empty_like(pts)
        pix[:, 0] = pts[:, 0] * width
        pix[:, 1] = pts[:, 1] * height
        seg = np.hypot(np.diff(pix[:, 0]), np.diff(pix[:, 1])).astype(np.float32)
        pixel_branches.append((pix, seg, int(branch.get("depth", 0))))
        total += float(seg.sum())
    front = float(np.clip(progress, 0.0, 1.0)) * total
    gold: list[GoldPolyline] = []
    open_parts: list[OpenPolyline] = []
    cursor = 0.0
    for pix, seg, depth in pixel_branches:
        branch_len = float(seg.sum())
        if branch_len <= 0.0:
            continue
        if front >= cursor + branch_len - 1e-6:
            gold.append(GoldPolyline(points=pix, start_s=cursor, depth=depth))
        elif front <= cursor + 1e-6:
            open_parts.append(OpenPolyline(points=pix, depth=depth))
        else:
            need = front - cursor
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            idx = int(np.searchsorted(cum, need, side="right") - 1)
            idx = min(max(idx, 0), len(seg) - 1)
            frac = (need - float(cum[idx])) / max(float(seg[idx]), 1e-6)
            split = pix[idx] + (pix[idx + 1] - pix[idx]) * float(np.clip(frac, 0.0, 1.0))
            gold_pts = np.vstack([pix[: idx + 1], split[None, :]])
            if gold_pts.shape[0] >= 2:
                gold.append(GoldPolyline(points=gold_pts, start_s=cursor, depth=depth))
            open_pts = np.vstack([split[None, :], pix[idx + 1 :]])
            if open_pts.shape[0] >= 2:
                open_parts.append(OpenPolyline(points=open_pts, depth=depth))
        cursor += branch_len
    return gold, open_parts, total


def _noise1d(s: float, phases: np.ndarray) -> float:
    value = (
        0.6 * math.sin(s * 0.05 + float(phases[0]))
        + 0.4 * math.sin(s * 0.13 + float(phases[1]))
        + 0.3 * math.sin(s * 0.31 + float(phases[2]))
    )
    return float(np.clip(value, -1.0, 1.0))


def apply(
    rgb: np.ndarray,
    events: list[StressEvent],
    palette: Palette,
    req: RenderRequest,
    *,
    as_of_ts: int | None = None,
    heal_days: float = 3.0,
) -> np.ndarray:
    """Draw open cracks and gold seams for all stress events."""
    del palette  # gold color is fixed; kept for a uniform effect signature
    if not req.flags.kintsugi or not events or req.strength <= 0.0:
        return rgb
    h, w = rgb.shape[:2]
    px = h / 1080.0
    now = float(req.as_of_ts if as_of_ts is None else as_of_ts)
    attenuation = zone_map(req, (h, w))
    # Three times supersampling is for small images; at 720p and above two times keeps
    # the gold seams smooth and avoids a 5760x3240 RGBA downsample at 1080p.
    ss = SUPERSAMPLE if h <= SMALL_IMAGE_HEIGHT else LARGE_IMAGE_SUPERSAMPLE
    if getattr(req, "fast", False):
        ss = min(ss, 2)
    big_size = (max(1, w * ss), max(1, h * ss))
    core_img: Image.Image | None = None
    bevel_img: Image.Image | None = None
    gold_img: Image.Image | None = None

    ordered = sorted(events, key=lambda e: (e.opened_at, e.id))
    recent_ids = {e.id for e in ordered[-MAX_EVENTS:]}
    light2d = np.array([LIGHT_DIR[0], LIGHT_DIR[1]], dtype=np.float32)
    light2d = light2d / np.float32(np.linalg.norm(light2d))

    for event in ordered:
        strong = event.healed_at is not None and event.severity >= HIGH_SEVERITY
        opacity = 1.0 if (event.id in recent_ids or strong) else LOW_OPACITY
        progress = heal_progress(event, now, heal_days) if event.healed_at is not None else 0.0
        gold_parts, open_parts, total = partition_branches(event.geometry, w, h, progress)
        if total <= 0.0:
            continue
        if open_parts:
            if core_img is None:
                core_img = Image.new("L", big_size, 0)
            if bevel_img is None:
                bevel_img = Image.new("L", big_size, 0)
            core_draw = ImageDraw.Draw(core_img)
            bevel_draw = ImageDraw.Draw(bevel_img)
            jitter_rng = derive(event.seed, "crackjit", event.id)
            core_w = max(1, int(round(max(1.4 * px, 1.0) * ss)))
            bevel_w = max(1, int(round(max(0.8 * px, 0.6) * ss)))
            open_fill = int(round(255 * opacity))
            offset = max(1.2 * px, 0.5) * ss * 0.7071
            for opart in open_parts:
                pts = opart.points.astype(np.float32) * np.float32(ss)
                jitter = (
                    np.asarray(jitter_rng.uniform(-0.4, 0.4, size=pts.shape), dtype=np.float32)
                    * px
                    * ss
                )
                jittered = pts + jitter
                coords = [(float(x), float(y)) for x, y in jittered]
                if len(coords) >= 2:
                    core_draw.line(coords, fill=open_fill, width=core_w, joint="curve")
                    bevel_coords = [(x + offset, y + offset) for x, y in coords]
                    bevel_draw.line(bevel_coords, fill=open_fill, width=bevel_w, joint="curve")
        if gold_parts:
            if gold_img is None:
                gold_img = Image.new("RGBA", big_size, GOLD_INIT)
            gold_draw = ImageDraw.Draw(gold_img)
            phases = derive(event.seed, "gold", event.id).uniform(0.0, 2.0 * np.pi, size=3)
            taper_len = max(0.06 * total, 1e-6)
            for gpart in gold_parts:
                pts = gpart.points.astype(np.float32) * np.float32(ss)
                seg = np.hypot(np.diff(gpart.points[:, 0]), np.diff(gpart.points[:, 1]))
                cum = np.concatenate([[0.0], np.cumsum(seg)])
                s_abs = gpart.start_s + cum
                base_w = max((2.0 + 1.6 * (1.0 - min(gpart.depth, MAX_DEPTH) / 4.0)) * px, 1.1)
                for i in range(pts.shape[0] - 1):
                    s_value = float(s_abs[i])
                    taper = float(
                        smoothstep(0.0, taper_len, s_value)
                        * smoothstep(0.0, taper_len, total - s_value)
                    )
                    width_px = max(0.6, base_w * (0.25 + 0.75 * taper))
                    dvec = gpart.points[i + 1] - gpart.points[i]
                    length = float(np.hypot(dvec[0], dvec[1]))
                    if length > 1e-6:
                        normal = np.array([-dvec[1], dvec[0]], dtype=np.float32) / length
                    else:
                        normal = np.zeros(2, dtype=np.float32)
                    ndl = float(normal @ light2d)
                    t = float(np.clip(0.5 + 0.35 * _noise1d(s_value, phases) + 0.25 * ndl, 0, 1))
                    color = GOLD_DARK + (GOLD_LIGHT - GOLD_DARK) * np.float32(t)
                    mid = 0.5 * (gpart.points[i] + gpart.points[i + 1])
                    mx = int(np.clip(mid[0], 0, w - 1))
                    my = int(np.clip(mid[1], 0, h - 1))
                    gold_zone = 0.6 + 0.4 * float(attenuation[my, mx])
                    strength_factor = min(1.0, 0.4 + 0.6 * req.strength)
                    alpha = int(round(255 * opacity * gold_zone * strength_factor))
                    gold_fill = (
                        int(color[0] * 255),
                        int(color[1] * 255),
                        int(color[2] * 255),
                        max(0, min(255, alpha)),
                    )
                    gold_draw.line(
                        [
                            (float(pts[i, 0]), float(pts[i, 1])),
                            (float(pts[i + 1, 0]), float(pts[i + 1, 1])),
                        ],
                        fill=gold_fill,
                        width=max(1, int(round(width_px * ss))),
                    )
            if opacity >= 0.99:
                _draw_sparkles(gold_draw, event, gold_parts, ss, px)

    resample = Image.Resampling.LANCZOS
    out = np.array(rgb, dtype=np.float32, copy=True)
    if core_img is not None and bevel_img is not None:
        core = np.asarray(_downsample(core_img, (w, h), resample), dtype=np.float32) / 255.0
        bevel = np.asarray(_downsample(bevel_img, (w, h), resample), dtype=np.float32) / 255.0
        if float(np.max(core)) > 0.0:
            shadow = gaussian_blur(core, 3.0 * px)
            shadow *= np.float32(0.20)
            shadow *= np.float32(-1.0)
            shadow += np.float32(1.0)
            out *= shadow[..., None]
            core_alpha = core * np.float32(0.9)
            np.clip(core_alpha, 0.0, 1.0, out=core_alpha)
            dark_color = np.array(CORE_COLOR, dtype=np.float32)
            out *= 1.0 - core_alpha[..., None]
            out += dark_color[None, None, :] * core_alpha[..., None]
            bevel *= np.float32(0.15)
            bevel *= np.float32(1.0) - core_alpha
            out += bevel[..., None]
    if gold_img is not None:
        gold_rgba = np.asarray(_downsample_box(gold_img, (w, h)), dtype=np.float32) / 255.0
        gold_alpha = np.clip(gold_rgba[..., 3], 0.0, 1.0)
        if float(np.max(gold_alpha)) > 0.0:
            gold_rgb = gold_rgba[..., :3]
            out *= 1.0 - gold_alpha[..., None]
            out += gold_rgb * gold_alpha[..., None]
            glow = gaussian_blur(gold_alpha, 4.0 * px)
            glow *= np.float32(0.4 * 0.25)
            for channel in range(3):
                out[..., channel] += glow * GOLD_GLOW_RGB[channel]
    np.clip(out, 0.0, 1.0, out=out)
    return out


def _downsample(image: Image.Image, size: tuple[int, int], resample: int) -> Image.Image:
    return image.resize(size, resample)


def _downsample_box(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Box-reduce supersampled gold by an integer factor; LANCZOS otherwise."""
    w, h = size
    if w > 0 and h > 0 and image.width % w == 0 and image.height % h == 0:
        factor = image.width // w
        if factor == image.height // h and factor in (2, 3, 4):
            return image.reduce(factor)
    return image.resize(size, Image.Resampling.LANCZOS)


def _draw_sparkles(
    draw: ImageDraw.ImageDraw,
    event: StressEvent,
    gold_parts: list[GoldPolyline],
    ss: int,
    px: float,
) -> None:
    rng = derive(event.seed, "sparkle", event.id)
    count = int(rng.integers(1, 7))
    candidates: list[np.ndarray] = []
    for part in gold_parts:
        step = max(1, part.points.shape[0] // 12)
        for k in range(0, part.points.shape[0], step):
            candidates.append(part.points[k])
    if not candidates:
        return
    radius = max(1.0, 1.0 * px * ss)
    fill = (255, 245, 190, int(round(255 * 0.7)))
    for _ in range(count):
        point = candidates[int(rng.integers(0, len(candidates)))]
        cx = float(point[0]) * ss
        cy = float(point[1]) * ss
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=fill)
