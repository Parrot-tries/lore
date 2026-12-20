"""Repository tests: schema, grids, apps, events, rituals, stats, purge."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from lore.clock import FakeClock
from lore.model.grids import GRID_H, GRID_W, empty_grid
from lore.model.neglect import NeglectSample
from lore.store.repo import Repository


def test_meta_get_set(repo, clock) -> None:
    assert repo.get_meta("missing") is None
    assert repo.get_meta("missing", "fallback") == "fallback"
    repo.set_meta("paused", "1")
    assert repo.get_meta("paused") == "1"
    repo.set_meta("paused", "0")
    assert repo.get_meta("paused") == "0"


def test_grid_roundtrip_and_accumulation(repo) -> None:
    day = "2024-01-01"
    assert repo.get_day_grid(day, "traffic") is None
    delta = empty_grid()
    delta[10, 20] = 3
    repo.add_to_day_grid(day, "traffic", delta)
    stored = repo.get_day_grid(day, "traffic")
    assert stored is not None
    assert stored.shape == (GRID_H, GRID_W)
    assert int(stored[10, 20]) == 3
    more = empty_grid()
    more[10, 20] = 4
    more[11, 21] = 1
    repo.add_to_day_grid(day, "traffic", more)
    updated = repo.get_day_grid(day, "traffic")
    assert updated is not None
    assert int(updated[10, 20]) == 7
    assert int(updated[11, 21]) == 1


def test_grid_cap_and_validation(repo) -> None:
    day = "2024-01-01"
    big = empty_grid()
    big[0, 0] = 2**32 - 1
    repo.add_to_day_grid(day, "clicks", big)
    repo.add_to_day_grid(day, "clicks", big)
    stored = repo.get_day_grid(day, "clicks")
    assert stored is not None
    assert int(stored[0, 0]) == 2**32 - 1
    try:
        repo.add_to_day_grid(day, "bogus", empty_grid())
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for unknown layer")
    try:
        repo.add_to_day_grid(day, "traffic", np.zeros(5, dtype=np.uint32))
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for bad shape")


def test_grid_custom_shape_and_monitor(repo) -> None:
    small = np.ones((4, 5), dtype=np.uint32)
    repo.add_to_day_grid("2024-01-01", "traffic", small, monitor=1)
    stored = repo.get_day_grid("2024-01-01", "traffic", monitor=1)
    assert stored is not None
    assert stored.shape == (4, 5)
    assert repo.get_day_grid("2024-01-01", "traffic", monitor=0) is None
    repo.add_to_day_grid("2024-01-01", "traffic", np.ones((2, 2), dtype=np.uint32), monitor=1)
    replaced = repo.get_day_grid("2024-01-01", "traffic", monitor=1)
    assert replaced is not None
    assert replaced.shape == (2, 2)


def test_list_days_sorted_union(repo) -> None:
    repo.add_to_day_grid("2024-01-03", "traffic", empty_grid())
    repo.add_app_seconds("2024-01-01", "code", 10.0)
    repo.add_active_seconds("2024-01-02", 5.0)
    assert repo.list_days() == ["2024-01-01", "2024-01-02", "2024-01-03"]


def test_app_seconds_accumulate_and_range(repo) -> None:
    repo.add_app_seconds("2024-01-01", "code", 100.0)
    repo.add_app_seconds("2024-01-01", "code", 50.0)
    repo.add_app_seconds("2024-01-04", "games", 30.0)
    repo.add_app_seconds("2024-01-05", "comms", 20.0)
    result = repo.get_app_seconds("2024-01-01", "2024-01-04")
    assert result == {"2024-01-01": {"code": 150.0}, "2024-01-04": {"games": 30.0}}
    assert repo.list_categories() == ["code", "comms", "games"]


def test_active_seconds(repo) -> None:
    assert repo.total_active_seconds() == 0.0
    repo.add_active_seconds("2024-01-01", 100.0)
    repo.add_active_seconds("2024-01-01", 20.0)
    repo.add_active_seconds("2024-01-02", 30.0)
    assert repo.total_active_seconds() == 150.0
    assert repo.total_active_seconds(until_day="2024-01-01") == 120.0


def test_neglect_samples(repo) -> None:
    assert repo.latest_neglect_index() == 0.0
    assert repo.latest_neglect_index(0.25) == 0.25
    first = NeglectSample(1000, 3.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.2)
    second = NeglectSample(2000, 3.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
    repo.add_neglect_sample(first)
    repo.add_neglect_sample(second)
    assert repo.latest_neglect_index() == 0.6
    assert repo.neglect_index_as_of(1500) == 0.2
    assert repo.neglect_index_as_of(500, 0.4) == 0.4


def test_stress_event_lifecycle(repo) -> None:
    clock = repo.clock
    assert repo.next_stress_id() == 1
    event_id = repo.open_event("disk", "disk", 0.6, 7, {"branches": [], "length_total": 0.0})
    assert event_id == 1
    assert repo.next_stress_id() == 2
    open_events = repo.open_events()
    assert len(open_events) == 1
    assert open_events[0].key == "disk"
    assert open_events[0].healed_at is None
    repo.update_event_severity(event_id, 0.4)
    assert repo.open_events()[0].severity == 0.6
    repo.update_event_severity(event_id, 0.9)
    assert repo.open_events()[0].severity == 0.9
    repo.set_event_geometry(event_id, {"branches": [], "length_total": 1.5})
    assert repo.open_events()[0].geometry["length_total"] == 1.5
    healed_at = int(clock.now()) + 100
    repo.heal_event(event_id, healed_at)
    assert repo.open_events() == []
    events = repo.all_events()
    assert len(events) == 1
    assert events[0].healed_at == healed_at
    repo.heal_event(event_id, healed_at + 50)
    assert repo.all_events()[0].healed_at == healed_at
    repo.update_event_severity(event_id, 1.0)
    assert repo.all_events()[0].severity == 0.9


def test_all_events_until_ts(repo) -> None:
    clock = repo.clock
    first = repo.open_event("disk", "disk", 0.5, 1, {})
    clock.advance(1000)
    second = repo.open_event("cmd:x", "custom", 0.6, 2, {})
    repo.heal_event(first, int(clock.now()) + 500)
    assert [e.id for e in repo.all_events(until_ts=int(clock.now()) - 10)] == [first]
    assert [e.id for e in repo.all_events(until_ts=int(clock.now()) + 10)] == [first, second]


def test_rituals(repo, clock) -> None:
    assert repo.last_ritual("wipe") is None
    repo.add_ritual("wipe", 100)
    repo.add_ritual("wipe", 300)
    repo.add_ritual("tidy", 200)
    assert repo.last_ritual("wipe") == 300
    assert repo.last_ritual("tidy") == 200
    assert repo.last_ritual("wipe", until_ts=150) == 100
    assert repo.last_ritual("tidy", until_ts=10) is None


def test_stats_counts_days_and_size(repo) -> None:
    repo.add_to_day_grid("2024-01-02", "traffic", empty_grid())
    repo.add_to_day_grid("2024-01-01", "clicks", empty_grid())
    repo.add_app_seconds("2024-01-02", "code", 5.0)
    stats = repo.stats()
    assert stats.days == 2
    assert stats.first_day == "2024-01-01"
    assert stats.last_day == "2024-01-02"
    assert stats.counts["day_grids"] == 2
    assert stats.counts["day_apps"] == 1
    assert stats.size_bytes > 0
    assert stats.path.endswith("lore.sqlite")


def test_purge_clears_everything(repo) -> None:
    repo.add_to_day_grid("2024-01-01", "traffic", empty_grid())
    repo.add_app_seconds("2024-01-01", "code", 10.0)
    repo.set_meta("paused", "1")
    repo.open_event("disk", "disk", 0.5, 1, {})
    repo.purge()
    stats = repo.stats()
    assert all(count == 0 for count in stats.counts.values())
    assert stats.days == 0
    assert repo.list_days() == []
    repo.set_meta("paused", "0")
    assert repo.get_meta("paused") == "0"


def test_migrations_from_empty_file(tmp_path: Path, clock: FakeClock) -> None:
    path = tmp_path / "nested" / "lore.sqlite"
    repo = Repository(path, clock=clock)
    try:
        assert path.exists()
        repo.set_meta("k", "v")
        repo.close()
        again = Repository(path, clock=clock)
        try:
            assert again.get_meta("k") == "v"
        finally:
            again.close()
    finally:
        repo.close()


def test_two_connections_writing_concurrently(tmp_path: Path, clock: FakeClock) -> None:
    path = tmp_path / "concurrent.sqlite"
    errors: list[Exception] = []

    def worker(index: int) -> None:
        try:
            repo = Repository(path, clock=clock)
            try:
                for day in range(10):
                    repo.add_active_seconds(f"2024-01-{day + 1:02d}", float(index + 1))
            finally:
                repo.close()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    check = Repository(path, clock=clock)
    try:
        assert check.total_active_seconds() == 10.0 * (1 + 2 + 3 + 4)
        total = check.stats().counts["day_activity"]
        assert total == 10
    finally:
        check.close()
