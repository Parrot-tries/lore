"""Kintsugi geometry determinism, healing front and rendering."""

from __future__ import annotations

import numpy as np

from lore.model.stress import StressEvent
from lore.render.compose import EffectFlags, RenderRequest
from lore.render.kintsugi import GOLD_INIT, apply, generate_geometry, partition_branches

DAY = 86400.0
START = 1_700_000_000


def _event(
    event_id: int = 1,
    seed: int = 7,
    severity: float = 0.8,
    healed_at: int | None = None,
) -> StressEvent:
    return StressEvent(
        id=event_id,
        key="disk",
        kind="disk",
        severity=severity,
        opened_at=1000,
        healed_at=healed_at,
        seed=seed,
        geometry=generate_geometry(seed, event_id, severity),
    )


def _req(width: int = 320, height: int = 180, *, enabled: bool = True, as_of_ts: int = 10_000):
    return RenderRequest(
        width=width,
        height=height,
        style="slate",
        mode="dark",
        seed=7,
        as_of_ts=as_of_ts,
        strength=0.8,
        flags=EffectFlags(
            desire_paths=False,
            coffee_rings=False,
            click_pits=False,
            dust=False,
            moss=False,
            kintsugi=enabled,
        ),
        max_moss_coverage=0.35,
        legibility_budget=0.085,
        safe_zones=(),
        dust_level=0.0,
        neglect=0.0,
    )


def _polyline_len(points: np.ndarray) -> float:
    return float(np.hypot(np.diff(points[:, 0]), np.diff(points[:, 1])).sum())


def _total_length(geometry: dict) -> float:
    return sum(
        _polyline_len(np.asarray(b["points"], dtype=np.float64))
        for b in geometry["branches"]
        if len(b["points"]) >= 2
    )


def _gold_pixels(rgb: np.ndarray) -> int:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return int(((r > 0.30) & (r - b > 0.08) & (g > 0.20)).sum())


def _dark_pixels(rgb: np.ndarray) -> int:
    return int((rgb.max(axis=-1) < 0.13).sum())


def test_geometry_is_deterministic() -> None:
    assert generate_geometry(7, 1, 0.8) == generate_geometry(7, 1, 0.8)
    assert generate_geometry(8, 1, 0.8) != generate_geometry(7, 1, 0.8)
    assert generate_geometry(7, 2, 0.8) != generate_geometry(7, 1, 0.8)


def test_geometry_structure_and_bounds() -> None:
    geometry = generate_geometry(7, 3, 0.9)
    branches = geometry["branches"]
    assert len(branches) >= 1
    assert branches[0]["depth"] == 0
    assert geometry["length_total"] > 0.0
    for branch in branches:
        assert 0 <= branch["depth"] <= 3
        for x, y in branch["points"]:
            assert 0.0 <= x <= 1.0
            assert 0.0 <= y <= 1.0
            assert abs(x * 10000 - round(x * 10000)) < 1e-6
            assert abs(y * 10000 - round(y * 10000)) < 1e-6


def test_length_scales_with_severity() -> None:
    low = _total_length(generate_geometry(7, 2, 0.1))
    mid = _total_length(generate_geometry(7, 2, 0.5))
    high = _total_length(generate_geometry(7, 2, 1.0))
    assert low < mid < high


def test_partition_at_zero_and_one() -> None:
    geometry = generate_geometry(7, 1, 0.8)
    gold, open_parts, total = partition_branches(geometry, 320, 180, 0.0)
    assert gold == []
    assert len(open_parts) >= 1
    assert total > 0.0
    gold_full, open_full, _ = partition_branches(geometry, 320, 180, 1.0)
    assert open_full == []
    gold_len = sum(_polyline_len(p.points) for p in gold_full)
    assert abs(gold_len - total) < 1e-3


def test_partition_half_splits_the_front() -> None:
    geometry = generate_geometry(7, 1, 0.6)
    gold, open_parts, total = partition_branches(geometry, 320, 180, 0.5)
    gold_len = sum(_polyline_len(p.points) for p in gold)
    open_len = sum(_polyline_len(p.points) for p in open_parts)
    assert abs(gold_len - 0.5 * total) < 1e-2
    assert abs((gold_len + open_len) - total) < 1e-2


def test_partition_handles_empty_and_degenerate_geometry() -> None:
    assert partition_branches({}, 100, 60, 0.5) == ([], [], 0.0)
    degenerate = {"branches": [{"points": [[0.5, 0.5]], "depth": 0}]}
    assert partition_branches(degenerate, 100, 60, 0.5) == ([], [], 0.0)


def test_open_crack_draws_dark_core_and_bevel() -> None:
    rgb = np.full((180, 320, 3), 0.35, dtype=np.float32)
    out = apply(rgb, [_event(healed_at=None)], None, _req(), as_of_ts=10_000)  # type: ignore[arg-type]
    assert _dark_pixels(out) > 10
    assert _gold_pixels(out) == 0
    assert float(out.max()) > 0.36
    assert float(out.min()) < 0.35


def test_fully_healed_crack_is_gold_without_dark_core() -> None:
    rgb = np.full((180, 320, 3), 0.22, dtype=np.float32)
    healed = _event(healed_at=START)
    as_of = START + int(10 * DAY)
    out = apply(rgb, [healed], None, _req(as_of_ts=as_of), as_of_ts=as_of)  # type: ignore[arg-type]
    assert _dark_pixels(out) == 0
    assert _gold_pixels(out) > 20


def test_gold_pixels_increase_monotonically_with_progress() -> None:
    rgb = np.full((180, 320, 3), 0.22, dtype=np.float32)
    healed = _event(healed_at=START)
    counts = []
    for progress in (0.0, 0.25, 0.5, 0.75, 1.0):
        as_of = START + int(progress * 3.0 * DAY)
        out = apply(rgb, [healed], None, _req(as_of_ts=as_of), as_of_ts=as_of)  # type: ignore[arg-type]
        counts.append(_gold_pixels(out))
    assert counts[0] == 0
    assert counts[1] > 0
    assert all(a < b for a, b in zip(counts[1:], counts[2:], strict=False))
    fresh = apply(rgb, [healed], None, _req(as_of_ts=START), as_of_ts=START)  # type: ignore[arg-type]
    assert _dark_pixels(fresh) > 0


def test_kintsugi_disabled_or_empty_events_is_noop() -> None:
    rgb = np.full((90, 160, 3), 0.3, dtype=np.float32)
    event = _event(healed_at=None)
    disabled = apply(rgb, [event], None, _req(160, 90, enabled=False), as_of_ts=10_000)  # type: ignore[arg-type]
    assert np.array_equal(disabled, rgb)
    enabled = _req(160, 90, enabled=True)
    assert np.array_equal(apply(rgb, [], None, enabled, as_of_ts=10_000), rgb)  # type: ignore[arg-type]
    low_strength = RenderRequest(**{**_req(160, 90).__dict__, "strength": 0.0})
    assert np.array_equal(apply(rgb, [event], None, low_strength, as_of_ts=10_000), rgb)  # type: ignore[arg-type]


def test_many_events_render_with_old_events_low_opacity() -> None:
    rgb = np.full((120, 200, 3), 0.22, dtype=np.float32)
    events = [
        StressEvent(
            id=i + 1,
            key="disk",
            kind="disk",
            severity=0.5,
            opened_at=1000 + i,
            healed_at=2000 + i,
            seed=7,
            geometry=generate_geometry(7, i + 1, 0.5),
        )
        for i in range(30)
    ]
    out = apply(rgb, events, None, _req(200, 120, as_of_ts=10**9), as_of_ts=10**9)  # type: ignore[arg-type]
    assert out.shape == rgb.shape
    assert _gold_pixels(out) > 0
    assert GOLD_INIT[3] == 0
