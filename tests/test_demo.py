"""Demo simulator: determinism, realistic ranges and personas."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from lore.demo.simulate import PERSONAS, make_demo_clock, simulate
from lore.model.categories import CATEGORIES
from lore.store.repo import Repository

AS_OF = "2024-06-01"


def _run(tmp_path: Path, name: str, days: int, seed: int, persona: str):
    clock = make_demo_clock(AS_OF)
    repo = Repository(tmp_path / f"{name}.sqlite", clock=clock)
    simulate(repo, clock, days, seed, persona)
    return repo, clock


def test_demo_is_deterministic(tmp_path: Path) -> None:
    a, _ = _run(tmp_path, "a", 12, 7, "coder")
    b, _ = _run(tmp_path, "b", 12, 7, "coder")
    try:
        assert a.stats().counts == b.stats().counts
        assert a.list_days() == b.list_days()
        for day in a.list_days():
            for layer in ("traffic", "dwell", "clicks"):
                ga = a.get_day_grid(day, layer)
                gb = b.get_day_grid(day, layer)
                assert ga is not None and gb is not None
                assert np.array_equal(ga, gb)
        assert a.get_app_seconds("2024-05-01", AS_OF) == b.get_app_seconds("2024-05-01", AS_OF)
        events_a = a.all_events()
        events_b = b.all_events()
        assert [(e.id, e.key, e.opened_at, e.healed_at, e.severity) for e in events_a] == [
            (e.id, e.key, e.opened_at, e.healed_at, e.severity) for e in events_b
        ]
        assert [e.geometry for e in events_a] == [e.geometry for e in events_b]
    finally:
        a.close()
        b.close()


def test_demo_seed_changes_data(tmp_path: Path) -> None:
    a, _ = _run(tmp_path, "a", 10, 7, "coder")
    b, _ = _run(tmp_path, "b", 10, 8, "coder")
    try:
        ga = a.get_day_grid(a.list_days()[0], "traffic")
        gb = b.get_day_grid(b.list_days()[0], "traffic")
        assert ga is not None and gb is not None
        assert not np.array_equal(ga, gb)
    finally:
        a.close()
        b.close()


def test_demo_ranges(tmp_path: Path) -> None:
    repo, clock = _run(tmp_path, "r", 12, 7, "coder")
    try:
        stats = repo.stats()
        assert stats.days == 12
        assert repo.list_days()[-1] == AS_OF
        assert 3 <= stats.counts["stress_events"] <= 6
        assert stats.counts["day_apps"] > 0
        assert stats.counts["day_activity"] == 12
        assert clock.today() == AS_OF
        events = repo.all_events()
        assert any(e.healed_at is not None for e in events)
        assert all(0.0 < e.severity <= 1.0 for e in events)
        assert all(e.geometry["branches"] for e in events)
        assert set(repo.list_categories()) <= set(CATEGORIES)
        latest = repo.latest_neglect_index(0.0)
        assert 0.0 <= latest <= 1.0
        assert repo.total_active_seconds() > 0
        days = repo.list_days()
        traffic = repo.get_day_grid(days[0], "traffic")
        assert traffic is not None and int(traffic.sum()) > 0
    finally:
        repo.close()


@pytest.mark.parametrize("persona", list(PERSONAS))
def test_every_persona_runs(tmp_path: Path, persona: str) -> None:
    repo, _ = _run(tmp_path, persona, 4, 7, persona)
    try:
        assert repo.stats().days == 4
        categories = repo.list_categories()
        assert categories
        assert set(categories) <= set(CATEGORIES)
    finally:
        repo.close()


def test_unknown_persona_and_bad_days_raise(tmp_path: Path) -> None:
    clock = make_demo_clock(AS_OF)
    repo = Repository(tmp_path / "x.sqlite", clock=clock)
    try:
        with pytest.raises(ValueError):
            simulate(repo, clock, 5, 7, "wizard")
        with pytest.raises(ValueError):
            simulate(repo, clock, 0, 7, "coder")
    finally:
        repo.close()
