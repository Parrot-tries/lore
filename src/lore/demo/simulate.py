"""Demo simulator: realistic persona data written straight into a Repository."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np

from lore.clock import day_end_ts, parse_day, shift_day
from lore.model.grids import empty_grid, stamp_point, stamp_segment
from lore.model.neglect import NeglectSignals, sample_from_signals
from lore.render.kintsugi import generate_geometry
from lore.rng import derive

SECONDS_PER_DAY = 86400.0
EPOCH_ORDINAL = date(1970, 1, 1).toordinal()


@dataclass(frozen=True)
class Persona:
    """A simulated user: where they move, rest, click and what apps they use."""

    name: str
    targets: tuple[tuple[float, float], ...]
    dwell_sites: tuple[tuple[float, float], ...]
    click_sites: tuple[tuple[float, float], ...]
    categories: tuple[tuple[str, float], ...]
    arcs_per_hour: float = 6.0


CODER = Persona(
    name="coder",
    targets=(
        (0.10, 0.22),
        (0.18, 0.35),
        (0.25, 0.55),
        (0.32, 0.30),
        (0.40, 0.62),
        (0.48, 0.42),
        (0.14, 0.78),
        (0.35, 0.86),
        (0.52, 0.74),
        (0.78, 0.60),
        (0.86, 0.75),
        (0.70, 0.86),
        (0.93, 0.55),
        (0.44, 0.14),
        (0.58, 0.20),
        (0.50, 0.27),
    ),
    dwell_sites=((0.22, 0.34), (0.31, 0.52), (0.40, 0.30), (0.80, 0.62), (0.50, 0.20)),
    click_sites=((0.20, 0.40), (0.44, 0.50), (0.84, 0.70), (0.50, 0.22)),
    categories=(
        ("code", 0.56),
        ("terminal", 0.20),
        ("browser", 0.15),
        ("comms", 0.05),
        ("other", 0.04),
    ),
)

DESIGNER = Persona(
    name="designer",
    targets=(
        (0.12, 0.25),
        (0.30, 0.16),
        (0.50, 0.22),
        (0.70, 0.18),
        (0.86, 0.30),
        (0.20, 0.68),
        (0.38, 0.78),
        (0.55, 0.55),
        (0.72, 0.72),
        (0.84, 0.80),
        (0.35, 0.42),
        (0.65, 0.44),
    ),
    dwell_sites=((0.50, 0.50), (0.36, 0.40), (0.64, 0.60), (0.74, 0.32)),
    click_sites=((0.50, 0.50), (0.32, 0.62), (0.70, 0.42)),
    categories=(
        ("design", 0.50),
        ("browser", 0.20),
        ("media", 0.15),
        ("comms", 0.10),
        ("other", 0.05),
    ),
    arcs_per_hour=5.0,
)

GAMER = Persona(
    name="gamer",
    targets=(
        (0.40, 0.38),
        (0.46, 0.40),
        (0.52, 0.44),
        (0.58, 0.48),
        (0.44, 0.52),
        (0.50, 0.56),
        (0.56, 0.60),
        (0.60, 0.42),
        (0.42, 0.60),
        (0.54, 0.36),
    ),
    dwell_sites=((0.48, 0.48), (0.52, 0.52)),
    click_sites=((0.47, 0.47), (0.53, 0.50), (0.50, 0.55), (0.45, 0.52)),
    categories=(("games", 0.64), ("comms", 0.20), ("media", 0.11), ("other", 0.05)),
    arcs_per_hour=9.0,
)

PERSONAS: dict[str, Persona] = {p.name: p for p in (CODER, DESIGNER, GAMER)}


def day_start_ts(day: str) -> float:
    """Return midnight UTC of an ISO date as epoch seconds."""
    return float((parse_day(day).toordinal() - EPOCH_ORDINAL) * SECONDS_PER_DAY)


def make_demo_clock(as_of: str) -> Any:
    """Return a FakeClock placed at midnight UTC of the given day."""
    from lore.clock import FakeClock

    return FakeClock(day_start_ts(as_of))


def _pick_targets(
    rng: np.random.Generator, targets: tuple[tuple[float, float], ...], count: int
) -> np.ndarray:
    idx = rng.integers(0, len(targets), size=count)
    return np.array([targets[int(i)] for i in idx], dtype=np.float32)


def _quadratic(a: np.ndarray, ctrl: np.ndarray, b: np.ndarray, samples: int = 12) -> np.ndarray:
    t = np.linspace(0.0, 1.0, samples, dtype=np.float32)[:, None]
    return (1 - t) ** 2 * a + 2 * (1 - t) * t * ctrl + t**2 * b


def _bezier_control(rng: np.random.Generator, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    mid = 0.5 * (a + b)
    delta = b - a
    normal = np.array([-delta[1], delta[0]], dtype=np.float32)
    offset = float(rng.uniform(-0.16, 0.16))
    return mid + normal * offset


def _simulate_day_paths(
    persona: Persona,
    rng: np.random.Generator,
    active_seconds: float,
    day: str,
    repo: Any,
) -> None:
    hours = active_seconds / 3600.0
    n_arcs = int(min(max(round(hours * persona.arcs_per_hour), 6), 60))
    starts = _pick_targets(rng, persona.targets, n_arcs)
    ends = _pick_targets(rng, persona.targets, n_arcs)
    traffic = empty_grid()
    for i in range(n_arcs):
        a = starts[i]
        b = ends[i]
        ctrl = _bezier_control(rng, a, b)
        samples = _quadratic(a, ctrl, b, 12)
        for k in range(len(samples) - 1):
            stamp_segment(
                traffic,
                float(samples[k, 0]),
                float(samples[k, 1]),
                float(samples[k + 1, 0]),
                float(samples[k + 1, 1]),
            )
    repo.add_to_day_grid(day, "traffic", traffic)

    dwell = empty_grid()
    sites = persona.dwell_sites
    weights = rng.uniform(0.6, 1.4, size=len(sites))
    weights = weights / weights.sum()
    for (sx, sy), weight in zip(sites, weights, strict=True):
        units = max(1, int(active_seconds * 0.03 * float(weight)))
        for _ in range(6):
            px = float(sx + rng.normal(0.0, 0.012))
            py = float(sy + rng.normal(0.0, 0.010))
            stamp_point(dwell, px, py, max(1, units // 6))
    repo.add_to_day_grid(day, "dwell", dwell)

    clicks = empty_grid()
    total_clicks = max(1, int(active_seconds / 14.0 * float(rng.uniform(0.6, 1.4))))
    click_sites = persona.click_sites
    per_site = max(1, total_clicks // len(click_sites))
    for sx, sy in click_sites:
        for _ in range(5):
            px = float(sx + rng.normal(0.0, 0.006))
            py = float(sy + rng.normal(0.0, 0.005))
            stamp_point(clicks, px, py, max(1, per_site // 5))
    repo.add_to_day_grid(day, "clicks", clicks)


def _active_hours(rng: np.random.Generator, weekday: bool) -> float:
    mean = 6.5 if weekday else 3.0
    value = mean * float(np.exp(rng.normal(0.0, 0.32) - 0.5 * 0.32**2))
    return float(min(max(value, 0.4), 13.0))


@dataclass
class _HealthState:
    uptime_days: float = 0.0
    downloads: float = 8.0
    desktop: float = 2.0
    trash: float = 40.0
    disk: float = 0.70
    last_tidy_day: int = 0
    next_reboot_day: int = 10
    next_tidy_day: int = 22


def _plan_stress(seed: int, days: int) -> list[tuple[int, int, str, float]]:
    rng = derive(seed, "demo", "stress")
    count = 3 + int(rng.integers(0, 4))
    plans: list[tuple[int, int, str, float]] = []
    for i in range(count):
        span = max(days - 8, 4)
        open_day = 4 + int((i * span) // max(count, 1) + int(rng.integers(0, 4)))
        open_day = min(open_day, days - 2)
        duration = 1 + int(rng.integers(0, 6))
        kind = "disk" if i % 2 == 0 else "git"
        severity = float(rng.uniform(0.55, 0.95))
        plans.append((open_day, duration, kind, severity))
    return sorted(plans)


def simulate(repo: Any, clock: Any, days: int, seed: int, persona: str = "coder") -> None:
    """Write `days` of simulated activity into repo, advancing the FakeClock."""
    if persona not in PERSONAS:
        raise ValueError(f"unknown persona: {persona!r}")
    if days < 1:
        raise ValueError("days must be at least 1")
    profile = PERSONAS[persona]
    as_of = clock.today()
    first_day = shift_day(as_of, -(days - 1))
    rng = derive(seed, "demo", persona)
    health_rng = derive(seed, "demo", "health")
    stress_plan = _plan_stress(seed, days)
    health = _HealthState(
        next_reboot_day=9 + int(health_rng.integers(0, 8)),
        next_tidy_day=18 + int(health_rng.integers(0, 14)),
    )
    previous_index = 0.0
    active_events: list[tuple[int, int]] = []  # (event_id, heal_day_offset)

    for offset in range(days):
        day = shift_day(first_day, offset)
        clock.set(day_start_ts(day))
        current_day = clock.today()
        weekday = parse_day(day).weekday() < 5
        active_seconds = _active_hours(rng, weekday) * 3600.0
        _simulate_day_paths(profile, rng, active_seconds, current_day, repo)
        repo.add_active_seconds(current_day, active_seconds)

        noises = rng.uniform(0.75, 1.25, size=len(profile.categories))
        raw_shares = [
            share * float(noise)
            for (_category, share), noise in zip(profile.categories, noises, strict=True)
        ]
        share_total = sum(raw_shares) or 1.0
        for (category, _share), raw in zip(profile.categories, raw_shares, strict=True):
            seconds = active_seconds * raw / share_total
            if seconds > 0:
                repo.add_app_seconds(current_day, category, seconds)

        health.uptime_days += 1.0
        if offset >= health.next_reboot_day:
            health.uptime_days = 0.0
            health.next_reboot_day = offset + 9 + int(health_rng.integers(0, 8))
        if offset >= health.next_tidy_day:
            repo.add_ritual("tidy", int(day_end_ts(day, 0.0)) - 7200)
            health.downloads = float(health_rng.uniform(0, 4))
            health.desktop = float(health_rng.uniform(0, 3))
            health.trash = float(health_rng.uniform(10, 60))
            health.last_tidy_day = offset
            health.next_tidy_day = offset + 20 + int(health_rng.integers(0, 11))
        else:
            health.downloads += float(health_rng.uniform(1.0, 3.0))
            health.desktop += float(health_rng.uniform(0.1, 0.45))
            health.trash += float(health_rng.uniform(5.0, 25.0))
        health.disk = min(health.disk + 0.0007, 0.93)
        days_since_tidy = float(offset - health.last_tidy_day)
        signals = NeglectSignals(
            uptime_days=health.uptime_days,
            downloads_old_files=int(health.downloads),
            desktop_files=int(health.desktop),
            trash_mb=health.trash,
            disk_used_fraction=health.disk,
            days_since_tidy=days_since_tidy,
        )
        sample = sample_from_signals(signals, int(day_end_ts(day, 0.0)) - 3600, previous_index, 1.0)
        previous_index = sample.index_value
        repo.add_neglect_sample(sample)

        for open_day, duration, kind, severity in stress_plan:
            if offset == open_day:
                event_id = repo.next_stress_id()
                event_seed = int(derive(seed, "demo", "event", event_id).integers(1, 2**62))
                geometry = generate_geometry(event_seed, event_id, severity)
                key = "disk" if kind == "disk" else f"git:{event_seed % (16**12):012x}"
                opened = repo.open_event(key, kind, severity, event_seed, geometry)
                active_events.append((opened, open_day + duration))
        for event_id, heal_at in list(active_events):
            if offset == heal_at:
                repo.heal_event(event_id, int(clock.now()))
                active_events.remove((event_id, heal_at))
