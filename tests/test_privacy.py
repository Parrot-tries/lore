"""Privacy: stored data has only allowed categories, tables and geometry keys."""

from __future__ import annotations

import json
from pathlib import Path

from lore.collect.window import WindowCollector
from lore.demo.simulate import make_demo_clock, simulate
from lore.model.categories import CATEGORIES
from lore.store.repo import TABLES, Repository

ALLOWED_TABLES = {
    "meta",
    "day_grids",
    "day_apps",
    "day_activity",
    "neglect_samples",
    "stress_events",
    "rituals",
}


def test_table_list_is_the_documented_set() -> None:
    assert set(TABLES) == ALLOWED_TABLES


def test_demo_database_holds_only_allowed_data(tmp_path: Path) -> None:
    clock = make_demo_clock("2024-06-01")
    db_file = tmp_path / "privacy.sqlite"
    repo = Repository(db_file, clock=clock)
    try:
        simulate(repo, clock, 10, 7, "coder")
        stats = repo.stats()
        assert set(stats.counts) == ALLOWED_TABLES
        assert set(repo.list_categories()) <= set(CATEGORIES)
        for event in repo.all_events():
            assert set(event.geometry) <= {"branches", "length_total"}
            for branch in event.geometry["branches"]:
                assert set(branch) <= {"points", "depth"}
            assert set(event.geometry.keys()) == {"branches", "length_total"}
        raw = db_file.read_bytes()
        for forbidden in (b"http://", b"https://", b"Downloads", b"/home/", b"C:\\\\Users"):
            assert forbidden not in raw
        meta_keys = {row[0] for row in repo._conn.execute("SELECT key FROM meta").fetchall()}
        assert meta_keys <= {"install_id"}
    finally:
        repo.close()


def test_window_collector_never_stores_process_names(tmp_path: Path) -> None:
    sentinel = "SECRET-PROC-424242.exe"
    wc = WindowCollector(gate=None, count_always=True, poll_seconds=5.0, probe=lambda: sentinel)
    wc.poll_once(0.0)
    wc.poll_once(5.0)
    batch = wc.drain()
    assert sentinel not in repr(batch.app_seconds)
    assert set(batch.app_seconds) <= set(CATEGORIES)
    assert "424242" not in repr(batch.app_seconds)


def test_stress_event_geometry_contains_no_paths(tmp_path: Path) -> None:
    clock = make_demo_clock("2024-06-01")
    repo = Repository(tmp_path / "ev.sqlite", clock=clock)
    try:
        simulate(repo, clock, 10, 7, "designer")
        for event in repo.all_events():
            payload = json.dumps(event.geometry)
            assert str(tmp_path) not in payload
            assert "/" not in payload.replace("branches", "").replace("points", "")
            assert event.key == "disk" or (
                event.key.startswith("git:") and len(event.key) == 4 + 12
            )
    finally:
        repo.close()
